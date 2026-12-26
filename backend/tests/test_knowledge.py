import io
import zipfile

import pytest
from conftest import API

from app.decoders import documents
from app.decoders.documents import InvalidDocument, Piece
from app.processing import passages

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


def add(client, name, content, status=201):
    r = client.post(f"{URL}/documents", files={"file": (name, content)})
    assert r.status_code == status, r.text
    return r.json()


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
        ("a.xlsx", b"", "Only PDF"),
    ],
)
def test_files_that_cannot_be_read(client, name, content, problem):
    with pytest.raises(InvalidDocument, match=problem):
        documents.read(name, content)
    assert problem in add(client, name, content, status=400)["detail"]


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


def test_a_document_is_there_once_and_can_be_renamed(client):
    x = add(client, "old.txt", b"Something about tires")
    assert "“old”" in add(client, "again.txt", b"Something about tires", status=409)["detail"]
    r = client.put(f"{URL}/{x['id']}/title", json={"title": "Steering manual"})
    assert r.json()["title"] == "Steering manual"
    hits = client.get(f"{URL}/search", params={"text": "Lenkung"}).json()
    assert [h["entry"]["id"] for h in hits] == [x["id"]]


def test_limits(client, monkeypatch):
    monkeypatch.setattr("app.services.knowledge.MOST_BYTES", 10)
    add(client, "a.txt", b"x" * 11, status=413)
    monkeypatch.setattr("app.services.knowledge.MOST_LETTERS", 20)
    assert "Delete something" in write(client, 409, kind="rule", title="a", text="b" * 21)["detail"]
    monkeypatch.setattr("app.services.knowledge.MOST", 1)
    write(client, kind="rule", title="a", text="b")
    assert "Delete one" in write(client, 409, kind="rule", title="a", text="b")["detail"]
