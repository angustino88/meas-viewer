"""The best passages are read again together with the question, see app/processing/reranking.py"""

import uuid

import numpy as np
import pytest
from sqlalchemy import event
from test_auth import entra  # noqa: F401
from test_hub import CASE, save
from test_workspaces import me, person

from app import benchmark_search
from app.core.db import get_engine, session_scope
from app.domain.models import KeptAnalysis, utcnow
from app.knowledge import entries, hybrid
from app.processing import reranking

REAL = reranking.there  # before conftest.py replaces it


def judge(monkeypatch, points):
    """`points`: what the model says about a passage with this word"""

    def scores(pairs):
        return [next((n for word, n in points.items() if word in text), -9.0) for _, text in pairs]

    monkeypatch.setattr(reranking, "there", lambda: True)
    monkeypatch.setattr(reranking, "scores", scores)


def test_both_orders_count(monkeypatch):
    texts = [("", "", x) for x in ("first", "second", "third")]
    assert hybrid.read_again("q", texts, False) == ([0, 1, 2], False), "without the model"
    judge(monkeypatch, {"third": 5, "first": 1, "second": -1})
    assert hybrid.read_again("q", texts, False)[0] == [0, 2, 1]
    judge(monkeypatch, {"first": -5, "second": -5.5, "third": -5.6})
    assert hybrid.read_again("q", texts, False) == ([0, 1, 2], True), "uncertain"
    judge(monkeypatch, {})
    assert hybrid.read_again("q", texts, False) == ([], True), "nothing is about it"
    assert hybrid.read_again("q", texts, True)[0] == [0, 1, 2], "it has the ID of a requirement"
    texts[2] = ("", "", "It is BMS_Volt here")
    assert hybrid.read_again("bms_volt", texts, False)[0] == [0, 1, 2], "the name of a signal"
    assert hybrid.read_again("BMS_Amps", texts, False)[0] == []
    many = [("", "", str(n)) for n in range(hybrid.AGAIN + 3)]
    judge(monkeypatch, {"0": 1})
    assert sorted(hybrid.read_again("q", many, False)[0]) == list(range(len(many)))


@pytest.mark.usefixtures("entra")
def test_in_the_search(monkeypatch):
    a, _ = person("Searches")
    save(a, title="Close", text="umbra umbra umbra", tags=[])
    save(a, title="Right", text="umbra and what it is", tags=[])

    def found(**more):
        with session_scope() as s:
            return [x.entry.title for x in entries.search(s, me(a), "umbra", 1, **more)]

    assert found() == ["Close"]
    judge(monkeypatch, {"what it is": 5, "umbra": -5})
    assert found() == ["Close"], "only who asks for it waits for the model"
    monkeypatch.setattr(hybrid, "SLOPE", 0.1)
    assert set(found(again=True)) <= {"Close", "Right"} and len(found(again=True)) == 1
    judge(monkeypatch, {})
    assert found(again=True) == []


def test_the_real_model(monkeypatch):
    if not REAL():
        pytest.skip("Run python install_models.py for the offline model test")
    monkeypatch.setattr(reranking, "there", REAL)
    right, wrong = reranking.scores([
        ("Warum zieht das Auto nach links?", "The brake at the front left drags."),
        ("Warum zieht das Auto nach links?", "The radio has no reception."),
    ])  # fmt: skip
    assert right > wrong
    assert reranking.scores([]) is None
    monkeypatch.setattr(reranking, "WAIT", 0.01)
    before = reranking.missed
    with reranking._lock:
        assert reranking.scores([("a", "b")]) is None
    assert reranking.missed == before + 1, "so that this order is not kept"


@pytest.mark.usefixtures("entra")
def test_the_benchmark_with_own_questions(capsys, monkeypatch):
    a, _ = person("Is counted")
    uid = me(a)
    case = save(a, title="Counted case", **CASE | {"cause": "Umbra table is late"})
    texts = ["Why is it late?", "Why is the umbra table late?", "Secret words of umbra"]
    with session_scope() as s:
        for text in texts:
            i = uuid.uuid4().hex
            s.add(KeptAnalysis(
                id=i, workspace_id=uid, user_id=uid, question=text, context={}, recording={"id": i},
                fingerprint=i, signals=[], steps=[], result={}, ruled_out={}, outcome="confirmed",
                case_id=case, text="", created_at=utcnow(),
            ))  # fmt: skip
        s.flush()
        assert [x for x in benchmark_search.questions(s) if x[2] == case] == [
            (uid, x, case, None) for x in texts[1:]
        ], "the case was written for the first one"
    assert benchmark_search.main([]) == 0
    out = capsys.readouterr().out
    assert "among the first" in out and "Too few" in out and "Secret" not in out


def test_a_learned_order():
    rng = np.random.default_rng(3)

    def one(n, useful):
        right = [False] * 6
        right[rng.integers(6)] = True
        share = [float(x) if useful else 0.5 for x in right]
        return benchmark_search.Judged(str(n % 40), right, [0.0] * 6, share, [100] * 6)

    _, more, low, _ = benchmark_search.learned([one(n, True) for n in range(120)])
    assert more > 0.3 and low > 0, "the words say it, and the fixed order does not know them"
    _, _, low, _ = benchmark_search.learned([one(n, False) for n in range(120)])
    assert low <= 0, "there is nothing to learn"


@pytest.mark.usefixtures("entra")
def test_what_was_found_is_loaded_together(monkeypatch):
    """There was a statement for each entry and each passage, 200 in one search."""
    a, _ = person("Loads")
    for n in range(20):
        save(a, title=f"Umbra {n}", text="umbra " * (n + 1), tags=[])
    asked = []

    def count(_, __, statement, *___):
        asked.append(statement)

    event.listen(get_engine(), "before_cursor_execute", count)
    try:
        with session_scope() as s:
            found = entries.search(s, me(a), "umbra", 50)
    finally:
        event.remove(get_engine(), "before_cursor_execute", count)
    assert len({x.entry.id for x in found}) == 20 and len(asked) < 15
    with session_scope() as s:
        again = entries.search(s, me(a), "umbra", 5)
        assert [x.entry.id for x in again] == [x.entry.id for x in found[:5]]
