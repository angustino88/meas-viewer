"""The code of a fix that stays with its case: it helps to find the case, and only people who can
edit the workspace see it."""

import json

import numpy as np
import pytest
from conftest import API, upload_ready, wait_for
from fake_ai import endpoint  # noqa: F401
from sqlalchemy import func, select
from test_assistant import FINISH, action, ask, report, run, url  # noqa: F401
from test_auth import entra  # noqa: F401
from test_kept_analyses import KEPT, archive, removed
from test_ticket_cases import decide
from test_ticket_changes import FOUND, TICKET, allowed, there  # noqa: F401
from test_ticket_export import table
from test_workspaces import create, person, share

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import CaseFix, KnowledgeWord
from app.knowledge import contract, fixes, hybrid
from app.processing import embedding
from app.services import ticket_changes

KNOWLEDGE = f"{API}/knowledge"
LINE = "!Temp_Valid || Temp_Outside"


def kept(b, project, endpoint):  # noqa: F811
    """A case that was kept from a ticket, together with its change"""
    r = b.post(f"{KNOWLEDGE}/documents", files={"file": ("Jira.csv", table(TICKET))},
               data={"domain": "ADAS"}, params={"workspace": project})  # fmt: skip
    assert r.status_code == 201, r.text
    x = r.json()
    wait_for(lambda: b.get(f"{KNOWLEDGE}/{x['id']}").json()["state"] == "ready")
    endpoint.says(FOUND)
    r = b.post(f"{KNOWLEDGE}/{x['id']}/cases?code=true")
    assert r.status_code == 200, r.text
    return x, r.json()


def search(b, project, text):
    r = b.get(f"{KNOWLEDGE}/search", params={"workspace": project, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def rows():
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(CaseFix))


@pytest.fixture
def two(entra):  # noqa: F811
    """Ann can edit, Bob can only read."""
    (ann, _), (bob, name) = person("Ann"), person("Bob")
    project = create(ann, "Radar")
    share(ann, project, name)
    yield ann, bob, project
    ann.delete(f"{API}/workspaces/{project}")


def test_only_who_can_edit_sees_the_code(two, there, allowed, endpoint):  # noqa: F811
    ann, bob, project = two
    x, group = kept(ann, project, endpoint)
    listed = ann.get(f"{KNOWLEDGE}/{x['id']}/cases")
    assert group["state"] == "proposed" and LINE not in listed.text and rows() == 0
    case = decide(ann, x, group, True)["case_id"]

    there_now = ann.get(f"{KNOWLEDGE}/{case}/fix").json()
    assert [y["path"] for y in there_now] == ["", "src/Radome.c", "test/Radome.c"]
    assert {y["name"] for y in there_now} == {"radar #12"} and LINE in there_now[1]["text"]
    assert "Heat when the temperature" in there_now[0]["text"]
    assert "secrets" not in json.dumps(there_now) and "Ann Lee" not in json.dumps(there_now)
    assert ann.get(f"{KNOWLEDGE}/{case}").json()["details"]["from_tickets"]["files"] == 2

    assert bob.get(f"{KNOWLEDGE}/{case}/fix").status_code == 403
    # Bob finds the case with a name that is only in the code, but does not get the code.
    assert "RADOME_LIMIT" not in json.dumps(FOUND)
    for b in (ann, bob):
        (hit,) = search(b, project, "RADOME_LIMIT")
        assert hit["entry"]["id"] == case
        for text in (json.dumps(hit), b.get(f"{KNOWLEDGE}/{case}").text):
            assert "RADOME_LIMIT" not in text

    # Somebody corrects the case: its code stays.
    body = {"kind": "case", "title": "Radome", "symptom": "Blind", "cause": "The heater was off"}
    assert ann.put(f"{KNOWLEDGE}/{case}", json=body).status_code == 200
    assert search(ann, project, "RADOME_LIMIT") and len(rows_of(case)) == 3
    # It is deleted with the case, and can be read again.
    assert ann.delete(f"{KNOWLEDGE}/{case}").status_code == 204
    assert rows() == 0
    decide(ann, x, group, None)
    (group,) = ann.get(f"{KNOWLEDGE}/{x['id']}/cases").json()["groups"]
    assert group["changes"] == []


def rows_of(case):
    with session_scope() as s:
        return [y.path for y in fixes.of_case(s, case)]


def test_it_is_embedded_before_anybody_asks(two, there, allowed, endpoint, monkeypatch):  # noqa: F811
    ann, _, project = two
    x, group = kept(ann, project, endpoint)
    case = decide(ann, x, group, True)["case_id"]
    told = []

    def encode(texts, query=False):
        """Only the code of the fix is about this question"""
        told.extend([] if query else texts)
        near = [query or "radome set heater" in y for y in texts]
        found = np.zeros((len(texts), 384), np.float32)
        found[np.arange(len(texts)), [0 if y else 1 for y in near]] = 1
        return found

    monkeypatch.setattr(embedding, "encode", encode)
    hybrid.fill()
    assert any("radome set heater" in y and "temp valid" in y for y in told)
    with session_scope() as s:
        empty = CaseFix.embedding.is_(None)
        assert not s.scalars(select(CaseFix.number).where(empty)).all()
        assert not s.scalars(select(KnowledgeWord).where(KnowledgeWord.word == "defrost")).all()
    (hit,) = search(ann, project, "defrost")
    assert hit["entry"]["id"] == case and "SetHeater" not in json.dumps(hit)


@pytest.mark.parametrize("policy", ["all", "off"])
def test_the_assistant_reads_it(two, there, allowed, endpoint, samples, monkeypatch, policy):  # noqa: F811
    ann, bob, project = two
    x, group = kept(ann, project, endpoint)
    decide(ann, x, group, True)
    monkeypatch.setattr(get_settings(), "ai_source_code", policy)
    m = upload_ready(ann, samples / "sample.asc", project)["id"]
    endpoint.says(action("read_case", text=FOUND["title"]), FINISH, report())
    a = run(ann, m, ask(ann, m))
    (step,) = a["steps"]
    assert (LINE in step["text"]) == (policy == "all")
    assert (LINE in endpoint.question()) == (policy == "all")
    if policy == "off":
        return
    seen = bob.get(url(m, a["id"]))
    assert "The heater of the radome was off" in seen.text, "the case itself"
    assert LINE not in seen.text and contract.BEGINS not in seen.text

    # Not in what a case keeps of an answer, and not in the archive
    offered = ann.get(f"{KNOWLEDGE}/answers/{a['id']}/steps", params={"workspace": project})
    assert offered.status_code == 200 and LINE not in offered.text
    # The next question of the conversation: as the policy is now
    monkeypatch.setattr(get_settings(), "ai_source_code", "off")
    endpoint.says(FINISH, report())
    asked = len(endpoint.asked)
    run(ann, m, ask(ann, m, after=a["id"]))
    assert LINE not in json.dumps(endpoint.asked[asked:])
    removed(ann, m)
    old = archive(ann, project)["rows"]
    assert len(old) == 2
    for y in old:
        whole = ann.get(f"{KEPT}/{y['id']}", params={"workspace": project})
        assert whole.status_code == 200 and LINE not in whole.text


def test_parts_and_names():
    code = "@@ -1,2 +1,2 @@ void A(void)\n-  if (Old_Flag)\n+  if (New_Flag) // cold\n   same();"
    change = ticket_changes.Change("a" * 300, "Why", code={"src/HeatCtl.c": f"{code}\n{code}"})
    found = fixes.pieces([change])
    assert [y["path"] for y in found] == ["", "src/HeatCtl.c", "src/HeatCtl.c"]
    assert found[1]["text"] == code and len(found[0]["name"]) == 200
    many = ticket_changes.Change("a", code={"a.c": "x = 1;\n" * 50_000})
    assert len(found := fixes.pieces([many])) == fixes.MOST_PASSAGES
    assert max(len(y["text"]) for y in found) <= fixes.LONGEST

    said = fixes.meaning("src/HeatCtl.c", code)
    assert said.startswith("heat ctl. cold.") and "new flag" in said and "{" not in said
    assert fixes.meaning("", "Heat it earlier") == "Heat it earlier"
