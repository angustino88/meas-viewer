"""Which tickets of an export are about the same problem, and which ones nobody can learn from.

This needs no AI, so it is done for all tickets when a worker reads the file. The AI then only reads
one group after the other when somebody asks for it, see ticket_cases.py.

Two tickets belong together when they have rare words in common, such as the name of a signal, a
trouble code or a part. With invented tickets, 94 % of the pairs that it makes are right, and it
finds 54 % of all, see tests/ticket_groups_quality.py. With the meanings too, it found more, but a
quarter of the pairs was wrong: “radar is blind” and “camera is blind” are two problems. A wrong
pair can hide a problem, and a missing one only costs a question more: the second case is shown
beside the similar one. The AI also says which tickets of a group do not belong to it.
"""

import hashlib
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.domain.models import Knowledge, KnowledgeKind, KnowledgePart, TicketGroup, new_id
from app.processing import passages

ALIKE = 0.28  # from 0 to 1
MOST_READ = 1_500  # letters of a ticket that are compared
MOST_POSTINGS = 100  # groups with the same word. With more, the word says nothing
MOST_WORDS = 40  # the rarest ones of a ticket
LEAST = 80  # bytes that people have written, without the facts. A Chinese letter has 3
FROM = "from_tickets"  # in the details of a case

WAITING, NOTHING, PROPOSED = "waiting", "nothing", "proposed"
KEPT, DECLINED = "kept", "declined"

_NO_PROBLEM = re.compile(
    r"\b(epic|story|new feature|feature|improvement|enhancement|change request|requirement)\b"
    r"|verbesserung|neue funktion|anforderung|改进|新功能|史诗|故事|需求|改善|新機能|エピック"
    r"|ストーリー|要求",
    re.IGNORECASE,
)  # fmt: skip
_REFUSED = re.compile(
    r"duplicate|won.?t|will not|cannot reproduce|can.?t reproduce|not reproducible|not a bug|"
    r"no bug|invalid|declined|rejected|incomplete|abandoned|obsolete|as designed|by design|"
    r"duplikat|nicht reproduzierbar|kein fehler|abgelehnt|unvollständig|ungültig|wird nicht|"
    r"重复|重複|不修复|无法重现|拒绝|无效|不完整|再現|却下|対応しない|無効|修正しない",
    re.IGNORECASE,
)


@dataclass
class Ticket:
    key: str
    title: str
    first: int  # its passages in the document
    last: int
    fields: dict[str, str]
    text: str = ""
    links: list[str] = field(default_factory=list)

    @property
    def left_out(self) -> str | None:
        """Why nobody can learn from it, by rules without an AI"""
        done = self.fields.get("resolution")  # None: the table has no such column
        if done == "":
            return "open"
        if done and _REFUSED.search(done):
            return "refused"
        if _NO_PROBLEM.search(self.fields.get("kind", "")):
            return "no_problem"
        return "short" if int(self.fields.get("said") or 0) < LEAST else None

    @property
    def stamp(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()[:16]


def tickets_of(s: Session, x: Knowledge) -> list[Ticket]:
    p = KnowledgePart
    rows = select(p.number, p.heading, p.text, p.fields).where(p.knowledge_id == x.id)
    found: list[Ticket] = []
    for number, heading, text, fields in s.execute(rows.order_by(p.number)):
        key, _, title = heading.partition(": ")
        if found and found[-1].key == key and fields is None:
            found[-1].text += f"\n\n{text}"
            found[-1].last = number
        else:
            links = (fields or {}).get("links", "").split()
            found.append(Ticket(key, title, number, number, fields or {}, text, links))
    return found


def make(s: Session, x: Knowledge) -> dict[str, int]:
    """Writes the groups of an export that was just read. Returns how many tickets were left out,
    by the reason. What people have decided about the tickets of an older export still counts."""
    known, read = _decided(s, x.workspace_id)
    left: Counter[str] = Counter()
    usable = []
    for t in tickets_of(s, x):
        if t.key in known or read.get(t.key) == t.stamp:
            left["known"] += 1
        elif why := t.left_out:
            left[why] += 1
        else:
            usable.append(t)
    # The one that says most is the one that others are compared with, and that the AI reads first.
    usable.sort(key=lambda t: (-_worth(t), t.first))
    rows = [
        {"id": new_id(), "knowledge_id": x.id, "tickets": [told(t) for t in group],
         "count": len(group), "worth": _worth(group[0]), "state": WAITING, "found": {}}
        for group in together(usable)
    ]  # fmt: skip
    if rows:
        s.execute(insert(TicketGroup), rows)
    return dict(left)


def told(t: Ticket) -> dict:
    return {"key": t.key, "title": t.title, "first": t.first, "last": t.last, "stamp": t.stamp,
            "links": t.links}  # fmt: skip


def _worth(t: Ticket) -> int:
    """How much can probably be learned from it: a long text, and a link to the solution"""
    return min(len(t.text), 5000) + 1500 * bool(t.links)


def _decided(s: Session, workspace_id: str) -> tuple[set[str], dict[str, str]]:
    """The tickets that people have decided about, and those in which the AI has found nothing, with
    a stamp of their text: when somebody has written more, it is worth another look."""
    g = TicketGroup
    rows = select(g.state, g.tickets).join(Knowledge, Knowledge.id == g.knowledge_id)
    rows = rows.where(Knowledge.workspace_id == workspace_id, g.state != WAITING)
    known, read = set(), {}
    for state, tickets in s.execute(rows):
        if state in (KEPT, DECLINED):
            known |= {t["key"] for t in tickets}
        elif state == NOTHING:
            read |= {t["key"]: t["stamp"] for t in tickets}
    cases = select(Knowledge.details).where(
        Knowledge.workspace_id == workspace_id, Knowledge.kind == KnowledgeKind.CASE
    )
    for details in s.scalars(cases):  # also when the export was deleted
        known |= set(details.get(FROM, {}).get("keys", ()))
    return known, read


def together(tickets: list[Ticket]) -> list[list[Ticket]]:
    """Each ticket goes to the group whose first ticket is most alike, or begins a new one."""
    counts = [Counter(_words(t)) for t in tickets]
    having = Counter(w for x in counts for w in x)
    groups: list[list[Ticket]] = []
    of_word: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for t, words in zip(tickets, counts, strict=True):
        weights = {
            w: (1 + math.log(n)) * math.log(1 + len(tickets) / having[w]) for w, n in words.items()
        }
        weights = dict(sorted(weights.items(), key=lambda x: (-x[1], x[0]))[:MOST_WORDS])
        long = math.sqrt(sum(x * x for x in weights.values())) or 1
        points: dict[int, float] = defaultdict(float)
        for w, x in weights.items():
            for n, y in of_word[w]:
                points[n] += x / long * y
        best = max(points, key=lambda n: (points[n], -n), default=None)
        if best is not None and points[best] >= ALIKE:
            groups[best].append(t)
            continue
        groups.append([t])
        for w, x in weights.items():
            if len(of_word[w]) < MOST_POSTINGS:
                of_word[w].append((len(groups) - 1, x / long))
    return groups


def _words(t: Ticket) -> list[str]:
    """Without the facts, which are the same for hundreds of tickets, without the comments, which
    are long and about other ideas too, and without short numbers: “at 120 km/h” is in all kinds of
    problems."""
    problem = t.text.partition("\n\n")[2].partition("Comment: ")[0]
    text = re.sub(r"https?://\S+", " ", problem)[:MOST_READ]
    words = passages.words_of(f"{t.title} {text}")
    return [x for x in words if len(x) > 3 or not x.isdigit()]
