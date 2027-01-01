"""How well a solved case fits to a recording"""

import pytest
from conftest import upload_ready
from test_assistant import FINISH, action, ask, clean, report, run  # noqa: F401
from test_auth import entra  # noqa: F401
from test_evidence import CASE, talk  # noqa: F401
from test_evidence import save as saved
from test_hub import K, person, save
from test_reranking import benchmark_search
from test_uds import listed

from app.core.db import session_scope
from app.domain.models import Folder, Knowledge, Measurement
from app.knowledge.contract import Case, Team
from app.services import fit
from app.services.fit import Read, Says
from app.storage.local import get_storage

BASE = {k: v for k, v in CASE.items() if k != "title"}


def of(client, recording, entry):
    r = client.get(f"{K}/found/{recording}/{entry}")
    assert r.status_code == 200, r.text
    return {x["about"]: (x["says"], x["text"]) for x in r.json()}


def test_what_a_tester_has_read(client, samples):
    m = upload_ready(client, samples / "diagnostics.blf")["id"]
    with session_scope() as s:
        assert fit.read(s, s.get_one(Measurement, m), get_storage()) is None, "nobody has looked"
    listed(client, m)
    with session_scope() as s:
        found = fit.read(s, s.get_one(Measurement, m), get_storage())
    assert found.codes >= {"P0301"} and len(found.vins) == 1
    assert all(did in fit.VERSIONS for _, did in found.versions)

    codes = "It stops with P0301-00"
    x = save(client, title="Misfire", **BASE | {"symptom": codes, "sharing": "local"})
    assert of(client, m, x)["Trouble codes"] == ("same", "P0301 is here too")
    x = save(client, title="Loss", **BASE | {"symptom": "P0301 and U0999", "sharing": "local"})
    assert of(client, m, x)["Trouble codes"][0] == "partly"
    x = save(client, title="Net", **BASE | {"symptom": "U0999", "sharing": "local"})
    assert of(client, m, x)["Trouble codes"][0] == "other"
    mf4 = upload_ready(client, samples / "sample.mf4")["id"]
    says, why = of(client, mf4, x)["Trouble codes"]
    assert says == "unknown" and "no tester" in why


def test_the_vehicle_and_the_version(client):
    unit = ("0x7E8", 0xF189)

    def vehicle(here, there):
        with session_scope() as s:
            return fit._vehicle(s, Case("", ""), Measurement(id="none"), None, here, there).says

    a, b = Read(vins=frozenset("a")), Read(vins=frozenset("b"))
    assert (vehicle(a, a), vehicle(a, b), vehicle(a, Read()), vehicle(None, a)) == (
        Says.SAME, Says.OTHER, Says.UNKNOWN, Says.UNKNOWN)  # fmt: skip

    def version(here=None, there=None, code=(), chosen=()):
        x = Case("", "", evidence={"code": [dict(project="BMS", version=v) for v in code]})
        return fit._version(None, here, there, x, chosen)

    old, new = Read(versions={unit: "0411"}), Read(versions={unit: "0412"})
    assert version(old, old).says == Says.SAME
    x = version(new, old)
    assert x.says == Says.OTHER and "0411 in the case, and 0412 here" in x.text
    assert version(new, Read(versions={("0x7EA", 0xF189): "0412"})).says == Says.UNKNOWN
    assert version(code=["4"], chosen=[("BMS", "4"), ("ESP", "1")]).says == Says.SAME
    assert version(code=["4"], chosen=[("BMS", "5")]).says == Says.OTHER
    assert version(code=["4"], chosen=[("ESP", "4")]).says == Says.UNKNOWN
    assert version().says == Says.UNKNOWN


def test_folders_and_tags(client, samples):
    here = upload_ready(client, samples / "sample.mf4")["id"]
    there = upload_ready(client, samples / "sample.blf")["id"]
    with session_scope() as s:
        m, origin = s.get_one(Measurement, here), s.get_one(Measurement, there)
        x = Case("", "", tags=["Model A"], recording=there)
        read = Read()

        def says(case=x, origin=origin):
            y = fit._vehicle(s, case, m, origin, read, read)
            return y.says, y.text

        assert says()[0] == Says.UNKNOWN
        common = {"workspace_id": m.workspace_id, "color": "blue"}
        one = Folder(name="Car 1", tags=["model a", "Winter"], **common)
        two = Folder(name="Car 2", tags=["Winter", "Model A"], **common)
        s.add_all([one, two])
        s.flush()
        m.folder_id = one.id
        assert says(origin=None) == (Says.PARTLY, "the tags of its folder fit: model a")
        of_team = Case("", "", team=Team("Confirmed", ["product=Model A"]))
        assert says(of_team, None)[0] == Says.PARTLY
        assert says(Case("", "", tags=["Model B"]), None)[0] == Says.UNKNOWN, "tags prove nothing"
        origin.folder_id = two.id
        assert says()[1].endswith("in a folder with the same tags")
        origin.folder_id = one.id
        assert says()[1].endswith("is in the same folder")
        origin.workspace_id = None
        assert fit._origin(s, x, m) is None, "nobody learns what is in another workspace"
        s.rollback()


def test_signals_and_control_units(client, blf, endpoint, talk):  # noqa: F811
    _, last = talk
    x = saved(client, analysis_id=last["id"], cause_number=0)["id"]
    assert of(client, blf["id"], x)["Signals"] == ("same", "2 of 2 are here")
    endpoint.says(action("read_case", text=CASE["title"]), FINISH, report())
    read = run(client, blf["id"], ask(client, blf["id"], question="Again?"))["steps"][0]["text"]
    assert "How well it fits to this recording:" in read
    assert "- Signals: same, 2 of 2 are here" in read and "- Version: unknown, " in read
    with session_scope() as s:
        space = s.get_one(Measurement, blf["id"]).workspace_id
        worth = benchmark_search.fitting(s, space, blf["id"], [x, "none"])
        assert worth[0] >= 1 and worth[1] == 0
        assert benchmark_search.fitting(s, space, None, [x]) is None
        m, case = s.get_one(Measurement, blf["id"]), s.get_one(Knowledge, x)
        x = Case("", "", evidence=case.evidence)
        more = case.evidence["signals"] + [{"name": "Strange_Name", "origin": ""}]
        _, some = fit._signals(s, Case("", "", evidence={"signals": more}), m, lambda *_: True)
        assert (some.says, some.text) == (
            Says.PARTLY, "2 of 3 are here, not here: Strange_Name")  # fmt: skip
        _, none = fit._signals(s, Case("", "", evidence={"signals": more[2:]}), m, lambda *_: True)
        assert none.says == Says.OTHER
        _, hidden = fit._signals(s, x, m, lambda *_: False)
        assert hidden.says == Says.UNKNOWN and "Look only in" in hidden.text
        text = "BrakeActive is Pressed, and Strange_Name is there"
        _, found = fit._signals(s, Case("", "", passages=[text], team=Team("", [])), m,
                                lambda *_: True)  # fmt: skip
        assert (found.says, found.text) == (
            Says.PARTLY, "BrakeActive of its text can be found here too")  # fmt: skip
    assert fit._unit({"BMS"}, {"bms", "esp"}).says == Says.SAME
    assert fit._unit({"BMS"}, {"esp"}).says == Says.OTHER
    assert fit._unit({"BMS"}, set()).says == fit._unit(set(), {"esp"}).says == Says.UNKNOWN


def test_only_who_may_read_both(entra, client, samples):  # noqa: F811
    a, _ = person("Has a case")
    b, _ = person("Has a recording")
    secret = save(a, title="Secret", **BASE | {"sharing": "local"})
    shared = save(a, title="Shared", **BASE)
    m = upload_ready(b, samples / "sample.mf4")["id"]
    assert b.get(f"{K}/found/{m}/{secret}").status_code == 404
    assert b.get(f"{K}/found/{m}/hub-{secret}").status_code == 404
    assert of(b, m, f"hub-{shared}")["Vehicle"][0] == "unknown"
    assert a.get(f"{K}/found/{m}/{shared}").status_code == 404


def test_what_is_unknown_changes_no_order():
    assert fit.worth([fit.Reason("", Says.UNKNOWN, "")] * 5) == 0
    assert benchmark_search.by_fit([2, 0, 1], [0, 0, 0]) == [2, 0, 1]
    assert benchmark_search.by_fit([0, 1, 2], [0, 0, 2.5]) == [2, 0, 1]
    assert benchmark_search.by_fit([0, 1, 2], [-1.5, 0, 0]) == [1, 0, 2]


@pytest.fixture(autouse=True)
def nothing_left(client):
    yield
    for x in client.get(K).json():
        client.delete(f"{K}/{x['id']}")
