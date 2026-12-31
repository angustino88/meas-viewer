"""The numbers about the knowledge, see knowledge/insights.py"""

import uuid
from datetime import timedelta

import pytest
from test_auth import entra  # noqa: F401
from test_hub import CASE, H, save
from test_workspaces import me, person

from app.core.db import session_scope
from app.domain.models import FixAttempt, KeptAnalysis, Knowledge, SystemRole, utcnow
from app.knowledge import insights

pytestmark = pytest.mark.usefixtures("entra")


def asked(uid, question, outcome="open", hours=None, thread=None, domain="Brakes", **values):
    i, at = uuid.uuid4().hex, utcnow() - timedelta(days=3)
    with session_scope() as s:
        s.add(KeptAnalysis(
            id=i, workspace_id=uid, user_id=uid, question=question,
            context={"thread": thread} if thread else {}, recording={"id": i}, fingerprint=i,
            signals=[], steps=[], result={"causes": [], "domain": domain}, ruled_out={},
            outcome=outcome, text="", created_at=at,
            confirmed_at=None if hours is None else at + timedelta(hours=hours), **values,
        ))  # fmt: skip
    return i


def test_numbers():
    a, _ = person("Has numbers")
    b, _ = person("Other team")
    boss, _ = person("Sees all", role=SystemRole.ADMIN)
    uid = me(a)
    entry = save(a, title="Counted", domain="Chassis and brakes", **CASE)
    begin = asked(uid, "Warum bremst das Auto?")
    asked(uid, "And now?", "confirmed", 4, thread=begin, cause=1, case_id=entry)
    asked(uid, "Why does it brake?", "confirmed", 2, cause=0, case_id=entry)
    asked(uid, "Why does it stop?", "confirmed", 10, cause=None, case_id=entry)
    asked(uid, "Why is it loud?", "wrong")
    asked(uid, "なぜ止まる", domain="")
    asked(uid, "Old", "confirmed", 1, cause=0, outdated=True)
    with session_scope() as s:
        at = s.get_one(Knowledge, entry).updated_at
        s.add(FixAttempt(entry_id=entry, workspace_id=me(b), user_id="x", seen=at, result="worked"))
    x = a.get(f"{H}/insights").json()
    whole = x["all"]
    assert (whole["problems"], whole["known"]) == (5, 4), "a conversation is one problem"
    assert (whole["first"], whole["among_first"], whole["hours"]) == (1, 2, 4)
    assert (whole["cases"], whole["proved"], whole["reproduced"], whole["used"]) == (1, 1, 1, 1)
    assert (whole["solved"], whole["unsolved"]) == (1, 0)
    assert {y["name"]: y["problems"] for y in x["domains"]} == {
        "Brakes": 4, "Chassis and brakes": 0, "General": 1,
    }  # fmt: skip
    assert {y["name"]: y["problems"] for y in x["languages"]} == {
        "English and others": 3, "German": 1, "Japanese": 1,
    }  # fmt: skip
    assert not any(uid in str(y) for y in (x["domains"], x["languages"]))
    assert b.get(f"{H}/insights").json()["all"]["problems"] == 0
    assert a.get(f"{H}/insights", params={"whole": True}).status_code == 403
    assert boss.get(f"{H}/insights", params={"whole": True}).json()["all"]["problems"] >= 5


def test_language():
    assert insights.language("Tại sao xe tự phanh?") == "Vietnamese"
    assert insights.language("为什么刹车") == "Chinese"
    assert insights.language("Warum ist der Druck zu hoch?") == "German"
    assert insights.language("Why did the brakes die down?") == "English and others"
