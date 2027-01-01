import hashlib
import io
import zipfile
from pathlib import Path

import pytest
from conftest import API, wait_for
from sqlalchemy import func, select, update
from test_auth import entra  # noqa: F401
from test_workspaces import create, person, share

from app.core.db import session_scope
from app.decoders import documents
from app.decoders.documents import InvalidDocument, Piece
from app.domain.models import Knowledge, KnowledgeKind, KnowledgePart, KnowledgeWord, utcnow
from app.knowledge import entries, reading
from app.knowledge.contract import FIELDS
from app.processing import passages
from app.storage.local import get_storage

URL = f"{API}/knowledge"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def pdf(*pages):
    """As small as a PDF with one line on each page can be"""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        said = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET"
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>"
        )
        objects.append(f"<< /Length {len(said)} >>\nstream\n{said}\nendstream")
    out, places = b"%PDF-1.4\n", []
    for i, x in enumerate(objects, 1):
        places.append(len(out))
        out += f"{i} 0 obj\n{x}\nendobj\n".encode()
    table = "".join(f"{x:010} 00000 n \n" for x in places)
    end = f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF"
    return out + f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}{end}".encode()


def docx(body, start=""):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        xml = f'{start}<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'
        z.writestr("word/document.xml", xml)
    return out.getvalue()


def paragraph(text, style=""):
    kind = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{kind}<w:r><w:t>{text}</w:t></w:r></w:p>"


def send(client, name, content, status=201, **data):
    r = client.post(f"{URL}/documents", files={"file": (name, content)}, data=data)
    assert r.status_code == status, r.text
    return r.json()


def add(client, name, content, **data):
    """Waits until it was read"""
    x = send(client, name, content, **data)
    assert (x["state"], x["pages"]) == ("waiting", None)
    return wait_for(lambda: next((y for y in done(client) if y["id"] == x["id"]), None))


def done(client):
    return [x for x in client.get(URL).json() if x["state"] != "waiting"]


def find(client, text, **params):
    hits = client.get(f"{URL}/search", params={"text": text, **params}).json()
    return [x["entry"]["title"] for x in hits]


def write(client, status=201, **body):
    r = client.post(URL, json=body)
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture(autouse=True)
def empty(client):
    yield
    for x in client.get(URL).json():
        assert client.delete(f"{URL}/{x['id']}").status_code == 204


def test_a_pdf_with_its_pages(client):
    x = add(client, "Brake spec.pdf", pdf("Limits of the brake", "Bremsdruck at most 180 bar"))
    assert (x["title"], x["pages"], x["kind"], x["by"]) == ("Brake spec", 2, "document", "Test")
    parts = client.get(f"{URL}/{x['id']}").json()["parts"]
    assert [(p["page"], p["text"]) for p in parts] == [
        (1, "Limits of the brake"),
        (2, "Bremsdruck at most 180 bar"),
    ]
    # In another language than the document
    hit = client.get(f"{URL}/search", params={"text": "brake pressure"}).json()[0]
    assert (hit["page"], hit["entry"]["id"]) == (2, x["id"])


def test_a_word_file_with_headings_and_a_table():
    cell = lambda x: f"<w:tc>{paragraph(x)}</w:tc>"  # noqa: E731
    table = f"<w:tbl><w:tr>{cell('Sensor')}{cell('Limit')}</w:tr></w:tbl>"
    body = paragraph("Pr\u00fcfung", "berschrift1") + paragraph("First &amp; second") + table
    found = documents.read("a.docx", docx(body)).pieces
    assert [(x.text, x.heading) for x in found] == [
        ("Pr\u00fcfung", True), ("First & second", False), ("Sensor | Limit", False),
    ]  # fmt: skip


def test_markdown_and_old_texts():
    found = documents.read("a.md", b"# Title\nSome text\n\n## Part ##\n\nMore").pieces
    assert [(x.text, x.heading) for x in found] == [
        ("Title", True), ("Some text", False), ("Part", True), ("More", False),
    ]  # fmt: skip
    assert documents.read("a.txt", "Prüfung".encode("cp1252")).pieces[0].text == "Prüfung"
    assert documents.read("a.txt", "Prüfung".encode("utf-16")).pieces[0].text == "Prüfung"


@pytest.mark.parametrize(
    "name, content, problem",
    [
        ("a.pdf", b"no pdf", "damaged"),
        ("a.pdf", pdf(""), "no text"),
        ("a.docx", b"no zip", "damaged"),
        ("a.docx", docx(paragraph("x"), '<!DOCTYPE a [<!ENTITY b "c">]>'), "damaged"),
        ("a.txt", b" \n\n ", "no text"),
    ],
)
def test_files_that_cannot_be_read(client, name, content, problem):
    with pytest.raises(InvalidDocument, match=problem):
        documents.read(name, content)
    x = add(client, name, content)
    assert x["state"] == "failed" and problem in x["error"]
    assert find(client, "x") == []


def test_long_texts_are_cut_at_sentences():
    text = "A sentence about the brake. " * 100
    found = passages.cut([Piece("Chapter", heading=True), Piece(text), Piece("Short"), Piece("x")])
    assert all(len(p.text) <= passages.LONG and p.heading == "Chapter" for p in found)
    assert all(p.text.endswith(".") for p in found[:-1])
    assert "".join(p.text for p in found).count("sentence") == 100
    assert found[-1].text.endswith("Short\n\nx")  # short ones stay together
    assert len(passages.cut([Piece("a", 1), Piece("b", 2)])) == 2  # but not over pages
    assert len("".join(p.text for p in passages.cut([Piece("x" * 5000)]))) == 5000


def test_the_best_passage_comes_first(client):
    write(client, kind="rule", title="Doors", text="A door warning during a drive is a loose plug.")
    rule = write(client, kind="rule", title="Battery", text="Below 11.5 V, check the generator.")
    case = write(
        client, kind="case", title="P0562 on the test track", symptom="Lamp on, voltage 10.8 V",
        cause="Generator belt was loose", fix="New belt",
    )  # fmt: skip
    find = lambda text: [  # noqa: E731
        x["entry"]["id"] for x in client.get(f"{URL}/search", params={"text": text}).json()
    ]
    assert find("P0562") == [case["id"]]
    assert set(find("Warum ist die Batteriespannung niedrig?")) == {rule["id"], case["id"]}
    assert find("why is the") == find("") == []
    assert find("100%_") == []


def test_cases_and_rules_can_be_changed(client, mf4):
    assert "symptom" in write(client, 400, kind="case", title="x", cause="y")["detail"]
    assert "title" in write(client, 400, kind="rule", title=" ", text="y")["detail"]
    body = {"kind": "case", "title": "Noise", "symptom": "a", "cause": "b"}
    x = write(client, **body, measurement_id=mf4["id"])
    assert x["details"]["recording"] == {"id": mf4["id"], "filename": mf4["filename"]}
    r = client.put(f"{URL}/{x['id']}", json={**body, "cause": "Wheel bearing"}).json()
    assert r["details"]["recording"]["id"] == mf4["id"]
    text = client.get(f"{URL}/{x['id']}").json()["parts"][0]["text"]
    # The name of the file is only for people: the text is what the AI gets.
    assert text == "Symptom: a\n\nCause: Wheel bearing"
    other = client.put(f"{URL}/{x['id']}", json={"kind": "rule", "title": "x", "text": "y"})
    assert other.status_code == 400


RULES = {
    "Supply voltage": "BatteryVoltage must stay between 11.5 V and 15 V while the engine runs.",
    "Sign of the yaw rate": "YawRate is positive to the left in all cars of this project.",
    "Radar needs 7 V": "Below 7 V at the battery the radar restarts and needs 2 s until it sees "
    "objects again.",
}


@pytest.mark.parametrize(
    "title, text, wanted",
    [
        ("Voltage while driving", "BatteryVoltage is between 12 V and 15 V when the engine is on.",
         "Supply voltage"),
        ("Bordnetz", "Die Batteriespannung muss bei laufendem Motor zwischen 11,5 V und 15 V "
         "liegen.", "Supply voltage"),
        ("YawRate", "The yaw rate is negative in a left turn.", "Sign of the yaw rate"),
        ("Coolant temperature", "WaterTemp must stay below 105 degC while the engine runs.", None),
        ("Radar range", "The radar sees objects up to 200 m, in rain 120 m.", None),
        ("", "", None), ("The", "It is what it is.", None),
    ],
)  # fmt: skip
def test_rules_that_say_nearly_the_same_or_the_opposite(client, title, text, wanted):
    for name, said in RULES.items():
        write(client, kind="rule", title=name, text=said)
    # A case or a document with these words is no rule.
    write(client, kind="case", title=title or "x", symptom=text or "x", cause=text or "x")
    body = {"title": title, "text": text}
    r = client.post(f"{URL}/similar", json=body)
    assert [x["title"] for x in r.json()] == ([wanted] if wanted else [])


def test_similar_entries_have_an_order_and_a_limit(client):
    said = "BatteryVoltage must stay above {} V while the engine runs."
    ids = [write(client, kind="rule", title="Voltage", text=said.format(n))["id"] for n in "12345"]

    def similar(**more):
        body = {"title": "Voltage", "text": said.format(4), **more}
        return [x["id"] for x in client.post(f"{URL}/similar", json=body).json()]

    assert similar()[0] == ids[3] and len(similar()) == entries.MOST_ALIKE
    assert ids[3] not in similar(without=ids[3]), "an entry that is changed is like itself"
    # Somebody has decided against it, which people should know.
    client.post(f"{URL}/marks", json={"ids": [ids[3]], "outdated": True})
    assert similar()[0] == ids[3]


def test_similar_entries_of_a_workspace_are_only_for_its_people(entra):  # noqa: F811
    (ann, _), (vic, vic_name), (eve, _) = map(person, ("Ann", "Vic", "Eve"))
    project = create(ann)
    share(ann, project, vic_name)
    rule = {"title": "Voltage", "text": "BatteryVoltage must stay above 11 V."}
    where = {"params": {"workspace": project}}
    assert ann.post(URL, json={"kind": "rule", **rule}, **where).status_code == 201

    def similar(b, **params):
        return b.post(f"{URL}/similar", json=rule, **params)

    assert [x["title"] for x in similar(vic, **where).json()] == ["Voltage"]
    assert similar(ann).json() == [], "another workspace"
    assert similar(eve, **where).status_code == 404


def test_a_document_is_there_once_and_can_be_renamed(client):
    x = add(client, "old.txt", b"Something about tires")
    again = send(client, "again.txt", b"Something about tires")
    assert (again["new"], again["id"], again["title"]) == (False, x["id"], "old")
    r = client.put(f"{URL}/{x['id']}/about", json={"title": "Steering manual"})
    assert r.json()["title"] == "Steering manual"
    hits = client.get(f"{URL}/search", params={"text": "Lenkung"}).json()
    assert [h["entry"]["id"] for h in hits] == [x["id"]]


def test_limits(client, monkeypatch):
    monkeypatch.setattr("app.knowledge.entries.MOST_BYTES", 10)
    send(client, "a.txt", b"x" * 11, status=413)
    assert "Only PDF" in send(client, "a.xls", b"", status=400)["detail"]
    monkeypatch.setattr("app.knowledge.entries.MOST_LETTERS", 20)
    assert "Delete something" in write(client, 409, kind="rule", title="a", text="b" * 21)["detail"]
    monkeypatch.setattr("app.knowledge.entries.MOST", 1)
    write(client, kind="rule", title="a", text="b")
    assert "Delete one" in write(client, 409, kind="rule", title="a", text="b")["detail"]


def test_a_document_that_failed_can_be_added_again(client):
    first = add(client, "a.pdf", b"no pdf")
    assert first["state"] == "failed"
    assert add(client, "b.pdf", b"no pdf")["title"] == "b"
    assert [x["title"] for x in client.get(URL).json()] == ["b"]


def test_files_that_are_there_need_not_be_sent(client):
    add(client, "a.txt", b"Tires")
    add(client, "b.pdf", b"no pdf")
    sums = [hashlib.sha256(x).hexdigest() for x in (b"Tires", b"no pdf", b"Doors")]
    assert client.post(f"{URL}/known", json={"checksums": sums}).json() == sums[:1]


def test_documents_wait_until_a_worker_reads_them(client, monkeypatch):
    monkeypatch.setattr(reading, "send", lambda: None)  # the messages are lost
    ids = [send(client, f"{i}.txt", f"Tire {i}".encode())["id"] for i in range(3)]
    files = [get_storage().document_path(i) for i in ids]
    summary = client.get(f"{URL}/summary").json()
    assert (summary["waiting"], summary["sets"]) == (3, [{"tags": [], "count": 0}])
    assert find(client, "tire") == []
    assert client.delete(f"{URL}/{ids[0]}").status_code == 204
    assert [x.exists() for x in files] == [False, True, True]
    # A worker that has stopped while it was reading this one
    with session_scope() as s:
        s.execute(update(Knowledge).where(Knowledge.id == ids[1]).values(busy_until=utcnow()))
    monkeypatch.undo()
    reading.send_waiting()
    wait_for(lambda: len(done(client)) == 2)
    assert set(find(client, "tire")) == {"1", "2"} and not any(x.exists() for x in files)
    assert entries.read_next() is None


def test_other_work_comes_between_many_documents(client, monkeypatch):
    sent = []
    monkeypatch.setattr(reading, "send", lambda: sent.append(1))
    for i in range(2):
        send(client, f"{i}.txt", f"Tire {i}".encode())
    monkeypatch.setattr(reading, "AT_ONCE", -1)
    reading.read_waiting()
    assert (len(done(client)), len(sent)) == (1, 3)  # one for the rest
    reading.read_waiting()
    assert len(done(client)) == 2


def test_a_file_that_stops_the_worker_is_given_up(client, monkeypatch):
    monkeypatch.setattr(reading, "send", lambda: None)
    x = send(client, "a.txt", b"Tire")
    with session_scope() as s:
        s.execute(update(Knowledge).where(Knowledge.id == x["id"]).values(tries=3))
    assert entries.read_next()
    assert "several times" in done(client)[0]["error"]


def test_tags_and_what_is_outdated(client):
    add(client, "Old limits.txt", b"Pressure 180 bar", tag=["ID.4", " Release  3 ", "id.4"])
    new = add(client, "New limits.txt", b"Pressure 200 bar", tag=["Release 4"])
    rule = write(client, kind="rule", title="For all", text="Pressure sensors drift")
    old = next(x for x in client.get(URL).json() if x["title"] == "Old limits")
    assert old["tags"] == ["ID.4", "Release 3"]
    sets = client.get(f"{URL}/summary").json()["sets"]
    assert sorted((x["tags"], x["count"]) for x in sets) == [
        ([], 1), (["ID.4", "Release 3"], 1), (["Release 4"], 1),
    ]  # fmt: skip
    # People find what has the tag. The assistant also uses what is for everything.
    assert find(client, "pressure", tag="release 3") == ["Old limits"]
    assert find(client, "pressure", tag=["Release 3", "id.4"]) == ["Old limits"]
    assert find(client, "pressure", tag=["Release 3", "Release 4"]) == []
    with session_scope() as s:
        space = s.get_one(Knowledge, new["id"]).workspace_id
        ask = lambda *tags: {  # noqa: E731
            x.entry.title for x in entries.search(s, space, "pressure", 6, tags, for_ai=True)
        }
        assert ask("Release 4") == {"New limits", "For all"}
        assert ask() == {"Old limits", "New limits", "For all"}
    body = {"ids": [old["id"], rule["id"]], "add": ["Brakes"], "remove": ["release 3"]}
    assert client.post(f"{URL}/marks", json={**body, "outdated": True}).status_code == 204
    now = {x["title"]: (x["tags"], x["outdated"]) for x in client.get(URL).json()}
    assert now == {
        "Old limits": (["ID.4", "Brakes"], True),
        "New limits": (["Release 4"], False),
        "For all": (["Brakes"], True),
    }
    with session_scope() as s:
        found = entries.search(s, space, "pressure", 6, for_ai=True)
        assert [x.entry.title for x in found] == ["New limits"]
    assert len(find(client, "pressure")) == 3  # people still find it
    chosen = {"ids": [old["id"], rule["id"]]}
    assert client.post(f"{URL}/remove", json=chosen).status_code == 204
    assert [x["title"] for x in client.get(URL).json()] == ["New limits"]


def test_the_index_goes_with_its_entry(client):
    x = write(client, kind="rule", title="Tires", text="Pressure " + "x" * 200)
    assert find(client, "x" * 200) == ["Tires"]
    client.put(f"{URL}/{x['id']}", json={"kind": "rule", "title": "Doors", "text": "Closed"})
    assert find(client, "tires pressure") == []
    client.delete(f"{URL}/{x['id']}")
    with session_scope() as s:
        rows = select(func.count()).where(KnowledgeWord.knowledge_id == x["id"])
        assert s.scalar(rows) == 0


def test_the_order_of_the_index_is_the_one_of_bm25():
    texts = ["brake brake door", "brake", "door " * 50 + "brake", "tire"]
    lengths, words = passages.counted(texts[:2])
    more, others = passages.counted(texts[2:])
    found = {"brake": [(0, words["brake"]), (1, others["brake"])], "window": []}
    assert list(passages.ranked([lengths, more], found)) == [(0, 0), (0, 1), (1, 0)]
    assert list(passages.ranked([], {"brake": []})) == []


def test_the_template_has_the_fields_and_can_be_added():
    """The file of Download template, see docs/manual/template.py"""
    path = Path(__file__).parents[2] / "frontend/src/features/assistant/knowledge-template.docx"
    pieces = documents.read(path.name, path.read_bytes()).pieces
    names = [*FIELDS[KnowledgeKind.CASE].values(), "Pattern in the recording", "Tags"]
    (case,) = (x.text for x in pieces if x.text.startswith("Field | Example"))
    assert [row.split(" | ")[0] for row in case.split("\n")] == ["Field", "Title", *names]
    assert any(x.text.startswith("Title | Rule | Tags") for x in pieces)
    assert {"Cases", "Case 1", "Rules"} <= {x.text for x in pieces if x.heading}


def test_fusion_keeps_the_tail_and_prefers_the_meaning():
    from app.knowledge.hybrid import WINDOW, fuse

    words = [(0, i) for i in range(WINDOW + 2)]
    semantic = [(1, 1), (0, 1), words[-1]]
    result = list(fuse(words, semantic))
    # What means the same counts more, and most of all what both of them have found.
    assert result[:4] == [(0, 1), (1, 1), words[-1], (0, 0)]
    assert len(result) == len(set(result)) == len(words) + 1


def test_semantic_search_respects_tags_and_changes(client, monkeypatch):
    import numpy as np

    from app.knowledge import hybrid
    from app.processing import embedding

    def encode(texts, *, query=False):
        return np.eye(1, 384, dtype=np.float32).repeat(len(texts), axis=0)

    monkeypatch.setattr(embedding, "encode", encode)
    x = write(client, kind="rule", title="Doors", text="Closed", tags=["A"])
    assert find(client, "fenêtre") == []
    hybrid.fill()
    assert find(client, "fenêtre", tag="B") == []
    assert find(client, "fenêtre", tag="A") == ["Doors"]
    with session_scope() as s:
        workspace = s.get(Knowledge, x["id"]).workspace_id
        assert not entries.search(s, "other", "fenêtre", 5)
        assert not entries.search(s, workspace, "fenêtre", 5, without=None, only=True, domain="X")
        found, _ = hybrid.ranked(s, "fenêtre", [], {x["id"]: 0}, None, {(0, 0): 0})
        assert not list(found)
    client.put(f"{URL}/{x['id']}", json={"kind": "rule", "title": "Other", "text": "Changed"})
    assert find(client, "fenêtre") == []
    hybrid.fill()
    monkeypatch.setattr(embedding, "encode", lambda *a, **kw: None)
    embedding._asked.clear()
    assert find(client, "fenêtre") == []
    assert find(client, "changed") == ["Other"]


def test_the_title_of_a_document_is_a_part_of_its_meaning(client, monkeypatch):
    import numpy as np

    from app.knowledge import hybrid
    from app.processing import embedding

    told = []

    def encode(texts, *, query=False):
        told.extend(texts)
        return np.eye(1, 384, dtype=np.float32).repeat(len(texts), axis=0)

    monkeypatch.setattr(embedding, "encode", encode)
    x = add(client, "Wiper.md", "# Fault\nIt stops at once.")
    hybrid.fill()
    assert told == ["Wiper. Fault. It stops at once."]
    r = client.put(f"{URL}/{x['id']}/about", json={"title": "Rear wiper", "tags": []})
    assert r.status_code == 200, r.text
    hybrid.fill()
    assert told[1:] == ["Rear wiper. Fault. It stops at once."]


def test_local_e5(client):
    from app.knowledge import hybrid
    from app.processing import embedding

    if not (embedding.MODEL / "model_quantized.onnx").exists():
        pytest.skip("Run python install_models.py for the offline model test")
    write(client, kind="rule", title="Glass", text="Open the windows.")
    hybrid.fill()
    assert find(client, "Làm sao mở cửa sổ?") == ["Glass"]


def test_what_is_nearest_when_no_word_fits(client, monkeypatch):
    """A question in another language is a bit further away from everything, see hybrid.py"""
    import numpy as np

    from app.knowledge import hybrid
    from app.processing import embedding

    # How similar each text is to every question
    near = {"Lamp": 0.785, "Wiper": 0.778, "Door": 0.77, "Seat": 0.74}

    def encode(texts, *, query=False):
        found = np.zeros((len(texts), 384), dtype=np.float32)
        for row, text in zip(found, texts, strict=True):
            row[0] = 1 if query else next((x for n, x in near.items() if n in text), 0)
            row[1] = (1 - row[0] ** 2) ** 0.5
        return found

    monkeypatch.setattr(embedding, "encode", encode)
    ids = {n: write(client, kind="rule", title=n, text="It works.", tags=["Near"]) for n in near}
    hybrid.fill()
    with session_scope() as s:
        space = s.get(Knowledge, ids["Lamp"]["id"]).workspace_id

        def found(text):
            hits = entries.search(s, space, text, 5, ["Near"])
            return {x.entry.title: x.unsure for x in hits}

        assert found("fenêtre") == {"Lamp": True, "Wiper": True}, "only what is nearly as close"
        assert found("lamp fenêtre") == {"Lamp": False}, "a word fits, so nothing uncertain"
        near["Lamp"], near["Wiper"] = 0.795, 0.788
        s.execute(update(KnowledgePart).values(embedding=None))
        s.commit()
        hybrid.fill()
        assert found("fenêtre") == {"Lamp": False, "Wiper": False}


def test_a_question_is_only_encoded_once(monkeypatch):
    import numpy as np

    from app.processing import embedding

    asked = []

    def encode(texts, *, query=False):
        asked.append(texts)
        return None if len(asked) == 1 else np.ones((1, 384), dtype=np.float32)

    monkeypatch.setattr(embedding, "encode", encode)
    assert embedding.of_question("a") is None
    assert all(embedding.of_question("a") is not None for _ in range(3))
    assert len(asked) == 2, "a failure is tried again"


def test_the_brake_lamp_in_another_language(client):
    """No word is the same, and its similarity is below the usual limit."""
    from app.knowledge import hybrid
    from app.processing import embedding

    if not (embedding.MODEL / "model_quantized.onnx").exists():
        pytest.skip("Run python install_models.py for the offline model test")
    texts = [
        "The gateway stops forwarding CAN messages after waking up from sleep.",
        "The car brakes automatically when an obstacle is detected.",
        "Below 11.5 V, check the generator.",
        "The brake lamp stays on after releasing the pedal.",
        "The engine oil pressure is low.",
    ]
    for n, text in enumerate(texts):
        write(client, kind="rule", title=f"Note {n}", text=text, tags=["Lamps"])
    hybrid.fill()
    assert find(client, "Vì sao đèn phanh vẫn sáng khi nhả bàn đạp?", tag="Lamps")[0] == "Note 3"
