"""How well the search of the knowledge finds the right passage. Run in `backend`:

    python tests/search_quality.py

It compares the search by words with the one that also compares meanings, on questions with known
answers from `search_quality.json`: about the user manual, and about invented entries of a vehicle.
It also asks what nothing here answers, because a search that always finds something looks good
otherwise. With the reranker, it does all of it again, tries a learned order, and looks whether two
cases about the same problem are found. And it shows what the code of the fixes adds, which ten of
the cases have. Change it when you change the search, and look at both halves: `tune` is there to
choose numbers, and `test` to see whether they are really better."""

import json
import os
import re
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
FOLDER = tempfile.mkdtemp()
os.environ |= {"DATABASE_URL": f"sqlite:///{FOLDER}/x.db", "DATA_DIR": FOLDER}

from sqlalchemy import select  # noqa: E402

from app import benchmark_search  # noqa: E402
from app.core.db import get_engine, session_scope  # noqa: E402
from app.decoders.documents import Piece  # noqa: E402
from app.domain.models import (  # noqa: E402
    Base,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    KnowledgeState,
    User,
    Workspace,
)
from app.knowledge import entries, fixes, hybrid, issues  # noqa: E402
from app.processing import embedding, reranking  # noqa: E402
from app.services import ticket_changes  # noqa: E402

MOST, FIRST = 10, 5  # so many passages are looked at. The assistant gets about the first ones
SETS = [("manual", "manual"), ("entries", "entry_questions")]
OF_FIXES = [("entries", "entry_questions"), ("entries", "fix_questions")]
KINDS = {
    "name": "Exact names and codes",
    "same": "Words of the text",
    "other": "Other words",
    "language": "Another language",
    "code": "Names in the code of a fix",
    "means": "What the code of a fix does",
}
NOTHING = {"far": "About something else", "near": "Vehicles, but not in there"}


def language(text: str) -> str:
    """Of the questions with the kind `language`"""
    for name, signs in (
        ("Japanese", "[\u3040-\u30ff]"),
        ("Chinese", "[\u4e00-\u9fff]"),
        ("Vietnamese", "[\u1ea0-\u1ef9ăâđêôơưàáãèéìíòóõùúý]"),
    ):
        if re.search(signs, text, re.IGNORECASE):
            return name
    return "German"


def fill(given: dict) -> dict[str, str]:
    """Which part of the answer a passage is: the ID of the entry, or the section of the manual"""
    names = {}
    with session_scope() as s:
        s.add(User(id="u", tenant_id="t", object_id="u", username="u", display_name="U"))
        s.flush()
        s.add_all(
            Workspace(id=w, tenant_id="t", owner_id="u", name=w) for w in ("manual", "entries")
        )
        s.flush()

        def add(workspace: str, kind: str, title: str, pieces: list[Piece]) -> str:
            # Not by chance: the vectors depend a bit on which texts are made together.
            x = Knowledge(
                id=f"{len(names) + 1:032}", workspace_id=workspace, kind=KnowledgeKind(kind),
                title=title, details={},
                tags=[], state=KnowledgeState.READY, added_by_id="u",
                size=sum(len(p.text) for p in pieces),
            )  # fmt: skip
            s.add(x)
            s.flush()
            entries._put(s, x, pieces)
            return x.id

        for key, kind, title, text in given["entries"]:
            names[add("entries", kind, title, [Piece(text)])] = key
        text = (HERE.parents[1] / "docs/manual/manual.md").read_text()
        pieces: list[Piece] = []
        for part in re.split(r"\n\n+", re.sub(r"!\[.*?\]\(.*?\)", "", text)):
            if m := re.match(r"#+ (.*?) \{#([\w-]+)\}", part):
                names[m[1]] = m[2]
                pieces.append(Piece(m[1], heading=True))
            elif part.strip():
                pieces.append(Piece(re.sub(r"\]\(#[\w-]+\)", "]", part)))
        add("manual", "document", "Meadas user manual", pieces)
    return names


def add_fixes(given: dict, names: dict[str, str]) -> None:
    ids = {key: i for i, key in names.items()}
    with session_scope() as s:
        for key, name, messages, path, code in given["fixes"]:
            change = ticket_changes.Change(name, messages, code={path: code})
            x = s.get_one(Knowledge, ids[key])
            fixes.save(s, x.id, fixes.pieces([change]))
            own = select(KnowledgePart).where(KnowledgePart.knowledge_id == x.id)
            entries._index(s, x, s.scalars(own.order_by(KnowledgePart.number)).all())
    hybrid.fill(600)


def ranks(
    given: dict, names: dict[str, str], sets: list = SETS, again: bool = False
) -> list[tuple[str, str, str, int]]:
    """For each question the set, the kind, the text and the place of the first right passage"""
    found = []
    with session_scope() as s:
        for where, of in sets:
            for text, right, kind in given[of]:
                place = 0
                # Of a single document, two passages at most would come
                entries.OF_ENTRY = MOST if where == "manual" else 2
                for i, hit in enumerate(entries.search(s, where, text, MOST, again=again), 1):
                    key = hit.part.heading if where == "manual" else hit.entry.id
                    if names.get(key) in right:
                        place = i
                        break
                found.append((where, kind, text, place))
    return found


def told(name: str, found: list[tuple[str, str, str, int]]) -> str:
    n = len(found)
    first = sum(p == 1 for *_, p in found) / n
    among, more = (sum(0 < p <= m for *_, p in found) / n for m in (FIRST, MOST))
    mean = sum(1 / p for *_, p in found if p) / n
    return f"{name:34}{n:5}{first:9.0%}{among:9.0%}{more:9.0%}{mean:8.2f}"


def show(title: str, found: list[tuple[str, str, str, int]]) -> None:
    print(f"\n{title:34}    n    first    top {FIRST}   top {MOST}     MRR")
    groups = defaultdict(list)
    for i, x in enumerate(found):
        groups[KINDS[x[1]]].append(x)
        if x[1] == "language":
            groups[f"  {language(x[2])}"].append(x)
        groups["Manual" if x[0] == "manual" else "Entries"].append(x)
        groups["tune" if i % 2 else "test"].append(x)
        groups["All"].append(x)
    languages = sorted(x for x in groups if x.startswith("  "))
    for name in (*KINDS.values(), *languages, "Manual", "Entries", "tune", "test", "All"):
        if groups[name]:
            print(told(name, groups[name]))


def without_answer(given: dict, again: bool = False) -> None:
    """How often something is found all the same, how much, and whether the assistant is told that
    it is uncertain"""
    print(f"\n{'Questions without an answer':34}    n    found  passages  uncertain")
    with session_scope() as s:
        for kind, name in NOTHING.items():
            texts = [text for text, k in given["nothing"] if k == kind]
            hits = [
                entries.search(s, w, x, FIRST, again=again)
                for w in ("manual", "entries")
                for x in texts
            ]
            some = [x for x in hits if x]
            count = sum(map(len, hits)) / len(hits)
            unsure = sum(x[0].unsure for x in some) / max(len(some), 1)
            print(f"{name:34}{len(hits):5}{len(some) / len(hits):9.0%}{count:10.1f}{unsure:11.0%}")


def times(given: dict, again: bool = False) -> None:
    """Of one search, with the vector of its question"""
    took = []
    with session_scope() as s:
        for text, *_ in given["entry_questions"]:
            embedding._asked.clear()
            began = time.perf_counter()
            entries.search(s, "entries", text, FIRST, again=again)
            took.append(1000 * (time.perf_counter() - began))
    half, most = np.percentile(took, [50, 95])
    print(f"\nA search takes {half:.0f} ms, and {most:.0f} ms for the slowest 5 %")


def learned_order(given: dict, names: dict[str, str]) -> None:
    """Whether an order that is learned from some of the questions is better for the others"""
    every = []
    with session_scope() as s:
        for where, of in SETS:
            entries.OF_ENTRY = MOST if where == "manual" else 2
            for text, right, _ in given[of]:
                hits = entries.search(s, where, text, hybrid.AGAIN)
                keys = [
                    names.get(x.part.heading if where == "manual" else x.entry.id) for x in hits
                ]
                texts = [hybrid.told(x.entry.title, x.part.heading, x.part.text) for x in hits]
                fits = [x in right for x in keys]
                if x := benchmark_search.judged(" ".join(sorted(right)), text, texts, fits):
                    every.append(x)
    fixed, more, low, high = benchmark_search.learned(every)
    print(f"\nA learned order instead of the fixed one: MRR {fixed:.3f} {more:+.3f}, with a chance "
          f"of 95 % between {low:+.3f} and {high:+.3f}")  # fmt: skip


def same_problems(given: dict) -> None:
    """How well the causes of two cases tell whether they are about the same problem, see
    knowledge/issues.py"""
    cases = {key: text for key, kind, _, text in given["entries"] if kind == "case"}

    def cause(text: str) -> str:
        return re.search(r"Cause: (.*?)(?: Fix:|$)", text, re.DOTALL)[1]

    for name, title in (("same_problem", "The same problem"), ("other_problem", "Another one")):
        pairs = [(cause(text), cause(cases[key])) for key, _, text in given[name]]
        both = reranking.scores([x for a, b in pairs for x in ((a, b), (b, a))])
        found = sum(
            a + b >= 2 * issues.SAME_CAUSE for a, b in zip(both[::2], both[1::2], strict=True)
        )
        print(f"{title:34}{len(pairs):5}{found / len(pairs):9.0%} taken for the same")


def main() -> None:
    given = json.loads((HERE / "search_quality.json").read_text())
    Base.metadata.create_all(get_engine())
    names = fill(given)
    hybrid.fill(600)
    with session_scope() as s:
        assert s.scalar(select(Knowledge.id)), "nothing was saved"
    both = hybrid.ranked
    hybrid.ranked = lambda s, text, words, *_, **__: (words, False)
    words = ranks(given, names)
    show("Only by words", words)
    hybrid.ranked = both
    now = ranks(given, names)
    show("Words and meanings", now)
    without_answer(given)
    times(given)
    if reranking.there():
        read = ranks(given, names, again=True)
        show("The best ones read again", read)
        without_answer(given, again=True)
        times(given, again=True)
        learned_order(given, names)
        print()
        same_problems(given)
    print("\nWorse than only by words:")
    for (*_, text, a), (*_, b) in zip(words, now, strict=True):
        if 0 < a <= FIRST and (not b or b > a):
            print(f"  {a} -> {b or 'not found'}: {text}")
    show("Without the code of the fixes", ranks(given, names, OF_FIXES))
    add_fixes(given, names)
    show("With the code of the fixes", ranks(given, names, OF_FIXES))


if __name__ == "__main__":
    main()
