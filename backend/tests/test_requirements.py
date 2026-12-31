"""Requirements from Excel and CSV files: how they are read, found and checked."""

import io
import zipfile
from xml.sax.saxutils import escape

import numpy as np
import pytest
from conftest import API, wait_for
from sqlalchemy import delete, select
from test_assistant import FINISH, action, ask, clean, one_step, report, run  # noqa: F401
from test_auth import entra  # noqa: F401
from test_knowledge import URL, add
from test_workspaces import create, person, share

from app.agent import tools
from app.core.db import session_scope
from app.decoders import documents, requirements
from app.decoders.documents import InvalidDocument
from app.domain.models import Knowledge, StatusRule
from app.processing import requirement
from app.processing.code_rule import Steps
from app.services import knowledge

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TABLE = (
    "ID,Title,Description,Status,Author,Created on\n"
    "BRK-REQ-1,Brake light,The brake light shall be on when braking.,Approved,Ann,1.2.26\n"
    "BRK-REQ-2,Speed,The speed shall never be above 400 km/h.,Draft,Bob,1.2.26\n"
)


def sheet(rows, shared):
    """Texts are in the shared list, numbers in the cell."""
    out = []
    for n, row in enumerate(rows, 1):
        cells = ""
        for i, x in enumerate(row):
            at = f"{chr(65 + i)}{n}"
            if isinstance(x, (int, float)):
                cells += f'<c r="{at}"><v>{x!r}</v></c>'
            elif x:
                shared.append(x)
                cells += f'<c r="{at}" t="s"><v>{len(shared) - 1}</v></c>'
        out.append(f'<row r="{n}">{cells}</row>')
    return f'<worksheet xmlns="{MAIN}"><sheetData>{"".join(out)}</sheetData></worksheet>'


def xlsx(*tables, start=""):
    shared: list[str] = []
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        names = links = ""
        for i, rows in enumerate(tables, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", start + sheet(rows, shared))
            names += f'<sheet name="S{i}" sheetId="{i}" r:id="rId{i}"/>'
            links += f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>'
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><sheets>{names}'
                                      "</sheets></workbook>")  # fmt: skip
        z.writestr("xl/_rels/workbook.xml.rels", f"<Relationships>{links}</Relationships>")
        texts = "".join(
            x if x.startswith("<si>") else f"<si><t>{escape(x)}</t></si>" for x in shared
        )
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{MAIN}">{texts}</sst>')
    return out.getvalue()


def upload(client, name="Brake.csv", content=TABLE, **data):
    content = content.encode() if isinstance(content, str) else content
    return add(client, name, content, **data)


# ---------------------------------------------------------------- the files


def test_an_excel_file_with_several_sheets():
    read_as = "<rPh sb='0' eb='3'><t>キュウセイドウ</t></rPh>"
    japanese = f"<si><r><t>急制動</t></r><r><t>時</t></r>{read_as}</si>"
    content = xlsx(
        [["History"], ["1.0", "First version"]],
        [
            ["Brake system"],
            ["Req. ID", "Text", "Priority", "Limit", "Owner", ""],
            ["", "Emergency braking"],
            ["AEB-1", "It shall brake.\nAt once.", "High", 0.30000000000000004, "Ann"],
            ["", "This goes on. " * 20],
            ["AEB-2", japanese, "", 12.0],
            ["AEB-3", ""],
        ],
    )
    found = requirements.read("a.xlsx", content).requirements
    assert [x.id for x in found] == ["AEB-1", "AEB-2"], "one without a text says nothing"
    first, second = (x.told() for x in found)
    assert first.startswith("It shall brake.\nAt once.\nThis goes on.")
    assert "Chapter: Emergency braking\nPriority: High\nLimit: 0.3" in first
    assert "Ann" not in first and "Owner" not in first
    assert second == "急制動時\nChapter: Emergency braking\nLimit: 12"


@pytest.mark.parametrize("names, wanted", [
    ("Object Identifier;Object Heading;Object Text", "Doors"),
    ("No.;ID;Beschreibung", "x"),
    ("编号;标题;需求描述", "x"),
    ("要件ID;件名;説明", "x"),
    ("Key;Summary;Description", "x"),
])  # fmt: skip
def test_the_names_of_the_columns(names, wanted):
    rows = f"sep=;\n{names}\n" + ("7;R-1;It shall stop." if names[:2] == "No" else
                                  "R-1;Stop;It shall stop.")  # fmt: skip
    (x,) = requirements.read("a.csv", b"", rows).requirements
    assert x.id == "R-1" and "It shall stop." in x.text


def test_csv_files_of_other_programs():
    text = 'ID\tText\tStatus\r\nR-1\t"Ä ""quoted""\nsecond line"\tNew\r\n'
    for code in ("utf-8", "utf-8-sig", "utf-16", "cp1252"):
        found = documents.read("A.CSV", text.encode(code))
        assert len(found.table.requirements) == 1
        assert [x.text for x in found.pieces] == ["R-1", 'Ä "quoted"\nsecond line\nStatus: New']


@pytest.mark.parametrize("name, content, problem", [
    ("a.csv", b"Time,Speed\n1,2\n", "names of the columns"),
    ("a.csv", b"\n\n", "names of the columns"),
    ("a.csv", b"ID,Text\n", "names of the columns"),
    ("a.xlsx", b"no zip", "damaged, or has a password"),
    ("a.xlsx", xlsx([["ID", "Text"], ["R-1", "x"]], start="<!DOCTYPE x>"), "damaged"),
    ("a.xls", b"", "Only PDF"),
])  # fmt: skip
def test_files_without_requirements(name, content, problem):
    with pytest.raises(InvalidDocument, match=problem):
        documents.read(name, content)


def test_large_files_are_refused(monkeypatch):
    content = xlsx([["ID", "Text"], *([f"R-{i}", "x"] for i in range(50))])
    monkeypatch.setattr(requirements, "MOST_ROWS", 20)
    with pytest.raises(InvalidDocument, match="20 rows"):
        documents.read("a.xlsx", content)
    monkeypatch.setattr(requirements, "MOST_XML", 500)
    with pytest.raises(InvalidDocument, match="too large"):
        documents.read("a.xlsx", content)


@pytest.mark.parametrize("status, meaning", [
    ("Rejected", "rejected"), ("OBSOLETE", "rejected"), ("Won't Do", "rejected"),
    ("Verworfen", "rejected"), ("已废弃", "rejected"), ("廃止", "rejected"),
    ("cancelled", "rejected"), ("not applicable", "rejected"),
    ("Draft", "draft"), ("In_Review", "draft"), ("not approved", "draft"), ("New", "draft"),
    ("In Bearbeitung", "draft"), ("评审中", "draft"), ("未承認", "draft"), ("未批准", "draft"),
    ("Approved", "used"), ("Implemented", "used"), ("freigegeben", "used"),
    ("已批准", "used"), ("承認済み", "used"),
    # Not known, so a person has to say it
    ("Not rejected", None), ("Not accepted", None), ("not yet agreed", None), ("Disagreed", None),
    ("to be confirmed", None), ("nicht akzeptiert", None), ("未删除", None), ("On hold", None),
    ("Partly agreed", None),
    ("30", None), ("R", None), ("Renewed", None),
])  # fmt: skip
def test_what_a_status_means(status, meaning):
    assert requirements.meaning_of(status) == meaning


def test_which_columns_can_be_the_status():
    rows = "ID;Text;Supplier Status;Note;Owner;status\n" + "".join(
        f"R-{i};x;{i % 3};note {i};Ann; In  review \n" for i in range(60)
    )
    found = requirements.read("a.csv", b"", rows)
    assert found.columns == ["Supplier Status", "status"], "not the notes, and no names of people"
    assert found.requirements[1].fields == {"Supplier Status": "1", "status": "In review"}
    assert requirements.named_status(found.columns) == "status"
    again = requirements.read(
        "a.csv", b"", "Text;ID;Note;status;Supplier Status;Owner\nx;R-1;;;;\n"
    )
    assert again.header == found.header, "in any order"


# ---------------------------------------------------------------- what a status means, by people


@pytest.fixture(autouse=True)
def nothing_said(client):
    """A workspace remembers it, also after its files were deleted"""
    yield
    with session_scope() as s:
        s.execute(delete(StatusRule))


def supplier(*values, more=""):
    """A file whose column nobody knows"""
    rows = "".join(f"S-{i},The horn shall sound.,{x}{',' if more else ''}\n"
                   for i, x in enumerate(values))  # fmt: skip
    return f"ID,Text,Supplier Status{more}\n{rows}"


def status_of(client, x, **chosen):
    url = f"/api/v1/knowledge/{x['id']}/status"
    if not chosen:
        return client.get(url).json()
    r = client.put(url, json=chosen)
    assert r.status_code == 200, r.text
    return r.json()["others"]


def again(client, x):
    return client.get(f"/api/v1/knowledge/{x['id']}").json()


SAID = {"Not agreed": "rejected", "30": "draft", "Not rejected": "used"}


def test_people_say_which_column_is_the_status(client):
    x = upload(client, content=supplier("Agreed", "Not agreed", "30", "Not rejected", "", "Agreed"))
    status = x["details"]["status"]
    assert (status["column"], status["chosen"], counts(x)) == (None, False, (6, 0, 0))
    found = status_of(client, x)
    assert found["proposed"] == "Supplier Status", "it is only proposed"
    (column,) = found["columns"]
    assert column["empty"] == 1 and column["values"][0] == {
        "value": "Agreed", "count": 2, "meaning": "used", "known": True}  # fmt: skip
    assert [v["known"] for v in column["values"][1:]] == [False] * 3
    before = again(client, x)["updated_at"]
    assert status_of(client, x, column="Supplier Status", values=SAID) == 0
    x = again(client, x)
    assert counts(x) == (6, 1, 1) and x["updated_at"] == before
    assert x["details"]["status"]["chosen"] and x["details"]["status"]["unknown"] == 0
    assert [p["state"] for p in x["parts"]] == [None, "rejected", "draft", None, None, None]
    assert "S-1" not in (got := for_ai(x, "horn")) and got[-1] == "S-2"
    assert all(v["known"] for v in status_of(client, x)["columns"][0]["values"])
    # Another mind, and then no status at all
    status_of(client, x, column="Supplier Status", values={"30": "rejected"})
    assert counts(again(client, x)) == (6, 2, 0), "the other values stay as they were"
    status_of(client, x, column=None)
    x = again(client, x)
    assert counts(x) == (6, 0, 0) and x["details"]["status"]["chosen"]
    assert status_of(client, x)["proposed"] is None


def test_a_file_that_people_have_filtered_before(client):
    """It needs no status, and nobody is asked"""
    x = upload(client, content="ID,Text,Priority\nR-1,The horn shall sound.,High\nR-2,x,Low\n")
    status = x["details"]["status"]
    assert (status["columns"], status["column"], status["proposed"]) == (["Priority"], None, None)
    assert for_ai(x, "horn") == ["R-1"]
    like = upload(client, "B.csv", supplier("Agreed"))
    assert like["details"]["status"]["proposed"] == "Supplier Status"
    status_of(client, like, column=None)
    assert again(client, like)["details"]["status"]["proposed"] is None


def test_the_next_files_need_no_question(client):
    x = upload(client, "A.csv", supplier("Not agreed", "30"))
    other = upload(client, "B.csv", supplier("30", "30"))
    usual = upload(client, "C.csv", content=MANY)
    assert status_of(client, x, column="Supplier Status", values=SAID) == 1
    assert counts(again(client, other)) == (2, 0, 2)
    assert again(client, usual)["details"] == usual["details"]
    same = upload(client, "D.csv", supplier("Not agreed", "Parked"))
    assert counts(same) == (2, 1, 0) and same["details"]["status"]["unknown"] == 1
    more = upload(client, "E.csv", supplier("Not agreed", more=",Priority"))
    assert counts(more) == (1, 1, 0), "with one more column"
    assert status_of(client, more, column="Supplier Status", values={"not  AGREED": "used"}) == 0
    assert counts(again(client, more)) == (1, 0, 0) and counts(again(client, x)) == (2, 1, 1)


def test_a_long_requirement_has_one_status(client):
    x = upload(client, content=f"ID,Text,Status\nR-1,{'long text ' * 300},Rejected\nR-2,x,\n")
    states = [p["state"] for p in again(client, x)["parts"]]
    assert counts(x) == (2, 1, 0) and states == ["rejected"] * (len(states) - 1) + [None]


def test_who_may_choose_the_status(entra):  # noqa: F811
    (ann, _), (vic, vic_name), (eve, _) = map(person, ("Ann", "Vic", "Eve"))
    project = create(ann)
    share(ann, project, vic_name)
    files = {"file": ("A.csv", supplier("30").encode())}
    where = {"params": {"workspace": project}}
    x = ann.post(f"{URL}/documents", files=files, **where).json()
    url = f"/api/v1/knowledge/{x['id']}/status"
    wait_for(lambda: ann.get(url).status_code == 200)
    assert [b.get(url).status_code for b in (vic, eve)] == [200, 404]
    assert [b.put(url, json={"column": None}).status_code for b in (vic, eve)] == [403, 404]
    assert ann.put(url, json={"column": "Text"}).status_code == 400
    bad = {"column": "Supplier Status", "values": {"30": "deleted"}}
    assert ann.put(url, json=bad).status_code == 422
    files = {"file": ("a.txt", b"some words")}
    none = ann.post(f"{URL}/documents", files=files, **where).json()
    assert ann.get(f"/api/v1/knowledge/{none['id']}/status").status_code == 400


# ---------------------------------------------------------------- is it met?


def steps(*of):
    """From each time on: true, false or not known"""
    states = {True: 2, False: 0, None: 1}
    return Steps(np.array([t for t, _ in of]), np.array([states[x] for _, x in of], np.int8))


SITUATION = steps((0, False), (100, True), (200, False), (300, True), (400, False), (500, None))


@pytest.mark.parametrize("when, must, delay, wrong, counts", [
    # In time each time, and what is outside of the situation does not matter
    (SITUATION, [(0, False), (110, True), (200, False), (305, True), (500, None)], 20,
     [], (2, 0, 0)),
    # Too late. All of it is shown
    (SITUATION, [(0, False), (150, True), (290, True), (500, None)], 20, [(100, 150)], (2, 0, 0)),
    # A short moment counts, but not at the end, where the signals come one after the other
    (SITUATION, [(0, True), (150, False), (151, True), (395, False), (500, None)], 20,
     [(150, 151)], (2, 0, 0)),
    # The situation ended before it had to be true
    (SITUATION, [(0, False), (500, None)], 150, [], (0, 2, 0)),
    # Something is missing
    (SITUATION, [(0, True), (90, None), (250, True), (500, None)], 20, [], (1, 0, 1)),
    (steps((0, None)), [(0, True), (500, None)], 20, [], (0, 0, 0)),
    # Always: how long it may be untrue
    (None, [(0, True), (50, False), (51, True), (100, False), (130, True), (500, None)], 0,
     [(50, 51), (100, 130)], (1, 0, 0)),
    (None, [(0, True), (50, False), (51, True), (100, False), (130, True), (500, None)], 10,
     [(100, 130)], (1, 0, 0)),
])  # fmt: skip
def test_when_a_requirement_is_met(when, must, delay, wrong, counts):
    x = requirement.check(when, steps(*must), 0, 500, delay, 10)
    assert list(zip(x.starts.tolist(), x.ends.tolist(), strict=True)) == wrong
    assert (x.applied, x.short, x.unclear) == counts
    assert x.known_ns + x.unknown_ns == 500


def test_a_part_of_the_recording():
    """The time that is allowed counts from the real beginning of the situation."""
    must = steps((0, False), (150, True), (500, None))
    x = requirement.check(SITUATION, must, 140, 260, 20, 10)
    assert (x.starts.tolist(), x.ends.tolist(), x.applied) == ([140], [150], 1)
    x = requirement.check(SITUATION, must, 210, 290, 20, 10)
    assert (len(x.starts), x.applied, x.unclear) == (0, 0, 0)


# ---------------------------------------------------------------- in the knowledge


MANY = "ID,Text,Status\n" + "".join(
    f"L-{i},The brake light shall be on.,{x}\n"
    for i, x in enumerate(["Rejected"] * 5 + ["Draft"] * 2 + ["Approved"] * 2)
)


def counts(entry):
    return tuple(entry["details"].get(k, 0) for k in ("requirements", "rejected", "drafts"))


def for_ai(entry, text):
    with session_scope() as s:
        place = s.get_one(Knowledge, entry["id"]).workspace_id
        return [x.part.heading for x in knowledge.search(s, place, text, 6, for_ai=True)]


def test_the_assistant_gets_no_rejected_requirements(client):
    x = upload(client, content=MANY)
    assert counts(x) == (9, 5, 2)
    assert for_ai(x, "brake light") == ["L-7", "L-8", "L-5", "L-6"], "approved ones first"
    assert for_ai(x, "L-3 brake light")[0] == "L-3", "it may ask for one"
    hits = client.get(f"{URL}/search", params={"text": "brake light"}).json()
    assert {h["state"] for h in hits} == {"rejected"}, "people find all, in the order of the file"
    parts = client.get(f"/api/v1/knowledge/{x['id']}").json()["parts"]
    assert [p["state"] for p in parts][4:8] == ["rejected", "draft", "draft", None]


def test_of_two_with_the_same_id_the_valid_one_counts(client):
    x = upload(client, content="ID,Text,Status\nR-1,old,Obsolete\nR-1,new,Approved\n")
    with session_scope() as s:
        place = s.get_one(Knowledge, x["id"]).workspace_id
        (found,) = knowledge.requirements(s, place, "r-1")
        assert (found.text.split("\n")[0], found.state) == ("new", None)


@pytest.fixture
def many(client):
    return upload(client, content=MANY)


def test_the_ai_hears_that_a_requirement_is_rejected(many, one_step):  # noqa: F811
    *_, said, checked = one_step(
        "brems speed",
        action("search_knowledge", text="L-0 L-5"),
        action("check_requirement", text="L-0", must="S1 >= 0"),
    )
    assert "“L-0”, REJECTED" in said["text"] and "“L-5”, only a draft" in said["text"]
    assert "REJECTED" in checked["text"] and checked["requirement"]["standing"] == "rejected"


@pytest.fixture
def said(client):
    x = upload(client, content=supplier("Not agreed", "30"))
    status_of(client, x, column="Supplier Status", values={"Not agreed": "used", "30": "used"})


def test_the_ai_hears_that_a_requirement_is_valid(said, one_step):  # noqa: F811
    *_, found, checked = one_step(
        "brems speed",
        action("search_knowledge", text="S-0"),
        action("check_requirement", text="S-0", must="S1 >= 0"),
    )
    assert "valid: the team has said so" in found["text"] and "valid: the team" in checked["text"]


@pytest.mark.parametrize("text, search, others", [
    ("当驾驶员踩下制动踏板时，制动灯应在0.3秒内点亮。",
     ["制动灯", "制动灯为什么不亮", "灯"], ["转向", "电池"]),
    ("ブレーキペダルを踏むと、ブレーキランプが点灯すること。",
     ["ブレーキランプ", "ﾌﾞﾚｰｷ", "点灯しない"], ["電池", "ハンドル"]),
])  # fmt: skip
def test_chinese_and_japanese_words_inside_of_a_sentence(client, text, search, others):
    x = upload(client, content=f"ID,Text\nR-1,{text}\nR-2,The horn shall sound.\n")
    for word in search:
        hits = client.get(f"{URL}/search", params={"text": word}).json()
        assert [h["heading"] for h in hits] == ["R-1"], word
    assert for_ai(x, f"{search[0]}R-2")[0] == "R-2", "an ID right beside other words"
    for word in others:
        assert client.get(f"{URL}/search", params={"text": word}).json() == []


@pytest.mark.parametrize("text, ids", [
    ("Is BRK-REQ-1 met?", ["is brk-req-1 met?", "brk-req-1"]),
    ("（AEB_12），and “X1”.", ["(aeb_12),and “x1”.", "aeb_12", "x1"]),
    ("12", ["12"]), ("after 12 s", ["after 12 s"]),
    ("请检查BRK-12和BRK-14", ["请检查brk-12和brk-14", "brk-12", "brk-14"]),
    ("ＢＲＫ－１２を確認", ["brk-12を確認", "brk-12"]),
    ("要件-7/BRK-3", ["要件-7/brk-3", "要件-7", "brk-3"]),
])  # fmt: skip
def test_what_can_be_an_id(text, ids):
    assert knowledge.named_in(text) == ids


def test_a_requirement_is_found_by_its_id(client):
    x = upload(client)
    assert x["kind"] == "document" and counts(x) == (2, 0, 1)
    more = "".join(f"X-{i},Light,The brake light shall be on. BRK-REQ-2\n" for i in range(9))
    upload(client, "More.csv", "ID,Title,Text\n" + more)
    words = {"text": "what does brk-req-2 say about the light"}
    hits = client.get(f"{URL}/search", params=words).json()
    assert (hits[0]["heading"], hits[0]["entry"]["title"]) == ("BRK-REQ-2", "Brake")
    assert "never be above 400" in hits[0]["text"] and "Bob" not in hits[0]["text"]
    assert len({(h["entry"]["id"], h["number"]) for h in hits}) == len(hits)
    assert client.get(f"{URL}/search", params={"text": "X-7"}).json()[0]["heading"] == "X-7"
    of = [h for h in hits if h["entry"]["title"] == "More"]
    assert len(of) == knowledge.OF_REQUIREMENTS, "each one is something else"


def test_the_next_version_replaces_the_older_one(client):
    old = upload(client, tag=["Model A"])
    other = upload(client, tag=["Model B"], content=TABLE + "BRK-REQ-9,Other,Text,,,\n")
    same_name = upload(client, tag=["Model A"], content="ID,Text\nFCW-1,It shall warn.\n")
    assert "replaces" not in same_name["details"], "it only has the same name"
    text = TABLE.replace("400", "300").replace("BRK-REQ-1", "BRK-REQ-3")
    new = upload(client, tag=["Model A"], content=text)
    assert new["details"]["replaces"] == {"new": 1, "changed": 1, "removed": 1}
    outdated = {x["id"]: x["outdated"] for x in client.get(f"{API}/knowledge").json()}
    assert outdated == {
        old["id"]: True, other["id"]: False, same_name["id"]: False, new["id"]: False,
    }  # fmt: skip
    hits = client.get(f"{URL}/search", params={"text": "BRK-REQ-2", "tag": "Model A"}).json()
    assert [h["entry"]["id"] for h in hits[:2]] == [new["id"], old["id"]], "the newer one first"
    with session_scope() as s:
        place = s.scalar(select(Knowledge.workspace_id).where(Knowledge.id == new["id"]))
        (x,) = knowledge.requirements(s, place, " brk-req-2 ", ["Model A"])
        assert "300" in x.text and x.id == "BRK-REQ-2"
        assert knowledge.requirements(s, place, "BRK-REQ-1", ["Model A"]) == []
        assert len(knowledge.requirements(s, place, "BRK-REQ-2")) == 2
        assert not knowledge.has_requirements(s, place, ["Model C"])


# ---------------------------------------------------------------- the assistant


def check(name="BRK-REQ-1", **more):
    return action("check_requirement", text=name, **more)


@pytest.fixture
def brake_file(client):
    """Before there is an AI, which would sort it first"""
    return upload(client)


@pytest.fixture
def checked(brake_file, one_step):  # noqa: F811
    """The results of these checks, after the signals were found"""

    def do(*checks):
        steps = one_step("brems speed", *checks)[1:]
        return [x["requirement"] for x in steps], [x["text"] for x in steps]

    return do


def test_a_requirement_that_is_met_or_not(checked):
    found, texts = checked(
        check(when="S1 == 0", must="S2 >= 0"),
        check(when="S1 == 0", must="S2 < 0"),
        check("BRK-REQ-2", must="S2 <= 400"),
        check(when="S2 > 5000", must="S1 == 1"),
        check(must="", when="S1 == 0"),
    )
    assert [x["state"] for x in found] == ["met", "not_met", "met", "untested", "unknown"]
    met, wrong, always, untested, unknown = found
    assert "The brake light shall be on" in met["text"], "always the text of the file"
    assert (met["when"], met["must"]) == ("BrakeActive == 0", "VehicleSpeed >= 0")
    assert met["applied"] == wrong["applied"] == wrong["total"] > 0 and met["times"] == []
    values = {v["name"]: v["value"] for v in wrong["times"][0]["values"]}
    assert "Released" in values["BrakeActive"] and "VehicleSpeed" in values
    assert always["when"] == "" and "When: always." in texts[2]
    assert "MET in this recording" in texts[0] and "NOT MET" in texts[1]
    assert "says nothing about it" in texts[3] and untested["total"] == 0
    assert unknown["why"] == "Because of check_requirement" and "CANNOT BE CHECKED" in texts[4]


def test_mistakes_in_a_check(checked):
    found, texts = checked(
        check("BRK-REQ-7", must="S1 == 1"), check(must="S1 =="), 
        check(must="S1 == 1", start_s=9000),
    )  # fmt: skip
    assert found == [None] * 3
    assert "no requirement “BRK-REQ-7”" in texts[0]
    assert "S1 ==" in texts[1] and "not in the recording" in texts[2]


def test_a_delay_that_the_requirement_allows(checked):
    (short, long_, always), texts = checked(
        check(when="S1 == 0", must="S2 < 0", least_s=0.2),
        check(when="S1 == 0", must="S2 < 0", least_s=9000),
        check(must="S2 < 0", least_s=9000),
    )
    assert (short["state"], long_["state"], long_["short"]) == ("not_met", "untested", 1)
    assert "ended before it had to be true" in texts[1] and always["state"] == "untested"
    assert "untrue for up to 9000 s" in texts[2]
    assert long_["delay_ns"] == 9000 * 10**9


def test_the_answer_has_the_last_check_of_each_one(client, blf, brake_file, endpoint):
    endpoint.says(
        action("search_knowledge", text="BRK-REQ-1"),
        action("find_signals", text="brems speed"),
        check(must="S2 < 0"),
        check(must="S2 >= 0"),
        check("BRK-REQ-2", must="S2 <= 400"),
        FINISH,
        report(causes=[{"title": "None", "likelihood": "high", "evidence": ["E5"]}]),
    )
    a = run(client, blf["id"], ask(client, blf["id"]))
    result = a["result"]["requirements"]
    assert [(x["id"], x["state"], x["step"]) for x in result] == [
        ("BRK-REQ-1", "met", "E5"), ("BRK-REQ-2", "met", "E6")]  # fmt: skip
    assert a["result"]["causes"][0]["evidence"] == ["E5"]
    assert "requirement “BRK-REQ-1”" in a["steps"][1]["text"]
    assert a["steps"][4]["sources"][0]["title"] == "Brake"
    assert "check_requirement: `text`" in endpoint.asked[0]["messages"][0]["content"]
    assert "with its ID whether" in endpoint.question()
    assert "must" in str(endpoint.asked[0])


def test_without_requirements_the_ai_is_not_told_of_them(client, blf, endpoint):
    endpoint.says(FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert "check_requirement" not in str(endpoint.asked) and a["result"]["requirements"] == []
    assert "check_requirement" not in tools.possible(True, True, True)
    assert a["steps"] == [] and "find_requirements" not in str(endpoint.asked)


# ---------------------------------------------------------------- always looked for


def fitting(entry, question, tickets=""):
    with session_scope() as s:
        place = s.get_one(Knowledge, entry["id"]).workspace_id
        return [x.part.heading for x in knowledge.fitting(s, place, question, tickets)]


def test_the_requirements_are_searched_before_the_first_step(client, blf, brake_file, endpoint):
    asked = len(endpoint.asked)
    endpoint.says(
        FINISH, report(causes=[{"title": "Light", "likelihood": "high", "evidence": ["E1"]}])
    )
    a = ask(client, blf["id"], question="Why is the brake light off at 12 s?")
    most = a["most_steps"]
    a = run(client, blf["id"], a)
    (x,) = a["steps"]
    assert (x["id"], x["action"], x["title"]) == (
        "E1", "find_requirements", "Search the requirements")  # fmt: skip
    assert x["detail"] == "BRK-REQ-1" and x["sources"][0]["title"] == "Brake"
    assert x["sources"][0]["requirement"] == "BRK-REQ-1"
    assert a["most_steps"] == most + 1, "it does not cost a step"
    told = endpoint.question(asked)
    assert "E1: find_requirements (BRK-REQ-1)" in told
    assert "requirement “BRK-REQ-1”" in told and "shall be on when braking" in told
    assert "has looked for the words" in endpoint.asked[asked]["messages"][0]["content"]
    assert a["result"]["causes"][0]["evidence"] == ["E1"]
    assert len(endpoint.asked) == asked + 2, "no question to the AI for it"

    # The next question of the conversation only gets what is new.
    endpoint.says(FINISH, report())
    b = ask(client, blf["id"], question="And the brake light later?", after=a["id"])
    assert run(client, blf["id"], b)["steps"] == []
    endpoint.says(FINISH, report())
    b = ask(client, blf["id"], question="Is the light or the speed wrong?", after=a["id"])
    assert [(x["id"], x["detail"]) for x in run(client, blf["id"], b)["steps"]] == [
        ("E2", "BRK-REQ-2")]  # fmt: skip


def test_when_no_requirement_has_the_words(client, blf, brake_file, endpoint):
    endpoint.says(FINISH, report())
    (x,) = run(client, blf["id"], ask(client, blf["id"], question="Is the battery empty?"))["steps"]
    assert x["detail"] == "none with these words" and x["sources"] == []
    assert "There can still be one" in x["text"]


def test_which_requirements_fit_a_question(client):
    lines = [f"C-{i},The vehicle shall send the message M{i}q.,Approved" for i in range(60)]
    lines += [f"H-{i},The vehicle shall sound the horn {i}.,Approved" for i in range(8)]
    lines += ["H-8,The horn shall never sound.,Rejected"]
    lines += ["W-1,The wiper shall clean the window.,Draft"]
    x = upload(client, content="\n".join(["ID,Text,Status", *lines]))
    assert fitting(x, "What does the vehicle do at 3 s?") == [], "nearly all have this word"
    horn = fitting(x, "Why is the horn of the vehicle silent?")
    assert len(horn) == 5 and all(i.startswith("H-") for i in horn) and "H-8" not in horn
    assert len(fitting(x, "Which message does the vehicle send?")) == 5, "together they say more"
    assert fitting(x, "Why does the wiper stop?") == ["W-1"]
    assert fitting(x, "Is C-7 or H-8 met when the wiper runs?") == ["C-7", "H-8"], "IDs first"
    assert fitting(x, "Why does it fail?", "Against C-9.\nSee also C-11") == ["C-9", "C-11"]
    assert fitting(x, "What is it?") == [] and fitting(x, "12") == []


def test_only_requirements_with_most_of_the_words(client):
    x = upload(client, content="ID,Text\nA-1,The brake light shall be red.\n"
                               "A-2,The light of the glove box shall be white.\n"
                               "A-3,The horn shall sound.\nA-4,The seat shall move.\n")  # fmt: skip
    assert fitting(x, "Why is the red brake light off?") == ["A-1"]


def test_semantic_requirements_keep_status_and_exact_id_priority(client, monkeypatch):
    from app.processing import embedding
    from app.services import hybrid

    def same_vector(texts, *, query=False):
        return np.eye(1, 384, dtype=np.float32).repeat(len(texts), axis=0)

    monkeypatch.setattr(embedding, "encode", same_vector)
    entry = upload(client, content=MANY)
    hybrid.fill()
    assert for_ai(entry, "đèn phanh") == ["L-7", "L-8", "L-5", "L-6"]
    assert for_ai(entry, "L-3 đèn phanh")[0] == "L-3"
    with session_scope() as s:
        place = s.get_one(Knowledge, entry["id"]).workspace_id
        hits = knowledge.fitting(s, place, "đèn phanh")
        assert [hit.part.heading for hit in hits][:2] == ["L-7", "L-8"]
        assert all(hit.part.state != "rejected" for hit in hits)
