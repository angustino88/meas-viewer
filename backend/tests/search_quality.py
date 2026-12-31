"""How well the search of the knowledge finds the right passage. Run in `backend`:

    python tests/search_quality.py

It compares the search by words with the one that also compares meanings, on questions with known
answers from `search_quality.json`: about the user manual, and about invented entries of a vehicle.
And it shows what the code of the fixes adds, which ten of the cases have.
Change it when you change the search, and look at both halves: `tune` is there to choose numbers,
and `test` to see whether they are really better."""

import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
FOLDER = tempfile.mkdtemp()
os.environ |= {"DATABASE_URL": f"sqlite:///{FOLDER}/x.db", "DATA_DIR": FOLDER}

from sqlalchemy import select  # noqa: E402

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
from app.services import fixes, hybrid, knowledge, ticket_changes  # noqa: E402

MOST = 5  # so many passages are looked at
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


def fill(given: dict) -> dict[str, str]:
    """Which part of the answer a passage is: the ID of the entry, or the section of the manual"""
    names = {}
    with session_scope() as s:
        s.add(User(id="u", tenant_id="t", object_id="u", username="u", display_name="U"))
        s.flush()
        s.add_all(Workspace(id=w, owner_id="u", name=w) for w in ("manual", "entries"))
        s.flush()

        def add(workspace: str, kind: str, title: str, pieces: list[Piece]) -> str:
            x = Knowledge(
                workspace_id=workspace, kind=KnowledgeKind(kind), title=title, details={},
                tags=[], state=KnowledgeState.READY, added_by_id="u",
                size=sum(len(p.text) for p in pieces),
            )  # fmt: skip
            s.add(x)
            s.flush()
            knowledge._put(s, x, pieces)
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
            knowledge._index(s, x, s.scalars(own.order_by(KnowledgePart.number)).all())
    hybrid.fill(600)


def ranks(given: dict, names: dict[str, str], sets: list = SETS) -> list[tuple[str, str, str, int]]:
    """For each question the set, the kind, the text and the place of the first right passage"""
    found = []
    with session_scope() as s:
        for where, of in sets:
            for text, right, kind in given[of]:
                place = 0
                # Of a single document, two passages at most would come
                knowledge.OF_ENTRY = MOST if where == "manual" else 2
                for i, hit in enumerate(knowledge.search(s, where, text, MOST), 1):
                    key = hit.part.heading if where == "manual" else hit.entry.id
                    if names.get(key) in right:
                        place = i
                        break
                found.append((where, kind, text, place))
    return found


def told(name: str, found: list[tuple[str, str, str, int]]) -> str:
    n = len(found)
    first = sum(p == 1 for *_, p in found) / n
    among = sum(p > 0 for *_, p in found) / n
    mean = sum(1 / p for *_, p in found if p) / n
    return f"{name:34}{n:5}{first:9.0%}{among:9.0%}{mean:8.2f}"


def show(title: str, found: list[tuple[str, str, str, int]]) -> None:
    print(f"\n{title:34}    n    first    top {MOST}     MRR")
    groups = defaultdict(list)
    for i, x in enumerate(found):
        groups[KINDS[x[1]]].append(x)
        groups["Manual" if x[0] == "manual" else "Entries"].append(x)
        groups["tune" if i % 2 else "test"].append(x)
        groups["All"].append(x)
    for name in (*KINDS.values(), "Manual", "Entries", "tune", "test", "All"):
        if groups[name]:
            print(told(name, groups[name]))


def main() -> None:
    given = json.loads((HERE / "search_quality.json").read_text())
    Base.metadata.create_all(get_engine())
    names = fill(given)
    hybrid.fill(600)
    with session_scope() as s:
        assert s.scalar(select(Knowledge.id)), "nothing was saved"
    both = hybrid.ranked
    hybrid.ranked = lambda s, text, words, *_: words
    words = ranks(given, names)
    show("Only by words", words)
    hybrid.ranked = both
    now = ranks(given, names)
    show("Words and meanings", now)
    print("\nWorse than only by words:")
    for (*_, text, a), (*_, b) in zip(words, now, strict=True):
        if a and (not b or b > a):
            print(f"  {a} -> {b or 'not found'}: {text}")
    show("Without the code of the fixes", ranks(given, names, OF_FIXES))
    add_fixes(given, names)
    show("With the code of the fixes", ranks(given, names, OF_FIXES))


if __name__ == "__main__":
    main()
