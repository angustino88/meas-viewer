"""Many tickets at once: the table that Jira exports as CSV or Excel, one row for each ticket.

Problems that were solved years ago are mostly in Jira. Here they become passages of the knowledge,
so that the search and the assistant find them. They are no requirements, although the columns look
the same: nothing has to be true because a ticket says it.

Names of people are taken out as for a single ticket, see ticket_people.py. Nothing is asked from
Jira, so this needs no token.
"""

import re
from collections import Counter
from dataclasses import dataclass

from app.decoders.documents import Document, Piece
from app.decoders.requirements import HEAD, plain, tidy
from app.services import ticket_links
from app.services.ticket_people import People
from app.services.ticket_text import short, without_repeats

# Without spaces and signs, in small letters: English, German, Chinese and Japanese
_KEYS = ("issuekey", "workitemkey", "key", "vorgangsschlüssel", "schlüssel",
         "问题关键字", "关键字", "課題キー", "キー")  # fmt: skip
_TYPES = ("issuetype", "workitemtype", "worktype", "vorgangstyp", "问题类型", "課題タイプ")
_TITLES = ("summary", "zusammenfassung", "概要", "主题", "要約")
_TEXTS = ("description", "beschreibung", "描述", "説明")
_COMMENTS = ("comment", "comments", "kommentar", "kommentare", "注释", "评论", "备注", "コメント")
_RESOLUTIONS = ("resolution", "lösung", "解决结果", "解決状況")
_PEOPLE = re.compile(
    r"^(assignee|reporter|creator|watchers?|bearbeiter|zugewiesen.*|autor|ersteller|beobachter|"
    r"经办人|报告人|创建者|关注者|担当者|報告者|作成者|ウォッチャー)$"
)
# What says nothing about the problem: IDs, times, votes, plans and links to files
_DULL = re.compile(
    r"id$|^id|^(created|updated|lastviewed|resolved|duedate|votes?|watches|projectlead|projecturl|"
    r"projecttype|projectdescription|attachments?|worklog|worklogs|logwork|security.*|erstellt|"
    r"aktualisiert|erledigt|fälligkeit.*|stimmen|anhang|anhänge|创建日期|已更新|附件|作成日|更新日|"
    r"添付ファイル)$|estimate|timespent|workratio|progress|sprint|rank|epic(colou?r|status|name)|"
    r"storypoints?|development|startdate|enddate|datum|schätzung|statuscategorychanged"
)
_NO_LINKS = re.compile(r"^(projecturl|attachments?|anhang|anhänge|附件|添付ファイル)$")
_KEY = re.compile(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*")
_REQUIRED = re.compile(r"requirement|anforderung|需求|要件|要求", re.IGNORECASE)
_OPEN = re.compile(r"^(unresolved|nicht erledigt|未解决|未解決)?$", re.IGNORECASE)
# As Jira writes a comment into a cell: 05/Jan/26 9:12 AM;ann;Could be ice.
_COMMENT = re.compile(r"([^;\n]{6,40});([^;\n]{1,120});(.*)", re.DOTALL)
MOST_TEXT = 6_000  # letters of a description
MOST_SAID = 4_000  # of all comments of a ticket. The newest ones say what it was
MOST_VALUE = 1_500  # of another column
A_SENTENCE = 25  # letters. A shorter value is a fact, such as the name of a component


@dataclass
class _Columns:
    names: list[str]
    key: int
    title: int
    kind: int
    text: int | None
    resolution: int | None
    comments: list[int]
    people: list[int]
    others: list[int]
    linked: list[int]  # those that can have links, also to the source code


def _columns(row: list[str]) -> _Columns | None:
    names = [plain(x) for x in row]

    def first(wanted: tuple[str, ...]) -> int | None:
        return next((names.index(x) for x in wanted if x in names), None)

    key, title, kind = first(_KEYS), first(_TITLES), first(_TYPES)
    if key is None or title is None or kind is None:
        return None
    text, resolution = first(_TEXTS), first(_RESOLUTIONS)
    comments = [i for i, x in enumerate(names) if x in _COMMENTS]
    people = [i for i, x in enumerate(names) if _PEOPLE.search(x)]
    known = {key, title, kind, text, resolution, *comments, *people}
    others = [i for i, x in enumerate(names) if x and i not in known and not _DULL.search(x)]
    shown = [_shown(x) for x in row]
    linked = [i for i, x in enumerate(names) if i not in people and not _NO_LINKS.search(x)]
    return _Columns(shown, key, title, kind, text, resolution, comments, people, others, linked)


def _shown(name: str) -> str:
    """Custom field (Root Cause)"""
    m = re.fullmatch(r"[^()]{3,40}\((.+)\)", name.strip())
    return tidy(m[1] if m else name)


def read(tables: list[list[list[str]]]) -> Document | None:
    """None: it is no export of tickets. A project can also keep its requirements in Jira: if most
    rows are of such a type, they stay requirements."""
    pieces: list[Piece] = []
    kinds: Counter[bool] = Counter()
    count, solved, says = 0, 0, False
    for rows in tables:
        heads = ((i, _columns(row)) for i, row in enumerate(rows[:HEAD], 1))
        first, of = next(((i, x) for i, x in heads if x), (0, None))
        if of is None:
            continue
        says |= of.resolution is not None
        for row in rows[first:]:
            row = row + [""] * (len(of.names) - len(row))
            key = row[of.key].strip()
            if not _KEY.fullmatch(key):
                continue
            kinds[bool(_REQUIRED.search(row[of.kind]))] += 1
            title, text, fields = _told(row, of)
            pieces += [Piece(f"{key}: {title}"[:200], heading=True, fields=fields), *text]
            done = bool(fields.get("resolution"))
            count, solved = count + 1, solved + done
    if not count or kinds[True] > kinds[False]:
        return None
    return Document(pieces, tickets=count, solved=solved if says else None)


def _told(row: list[str], of: _Columns) -> tuple[str, list[Piece], dict[str, str]]:
    """The title, the texts, and what ticket_groups.py has to know about it"""
    people = People()
    for i in of.people:
        if name := row[i].strip():
            people.add({"displayName": name})
    comments = []
    for i in of.comments:
        if said := row[i].strip():
            m = _COMMENT.fullmatch(said)
            if m:
                people.add({"name": m[2], "displayName": m[2]})
            comments.append(m[3] if m else said)

    resolution = row[of.resolution].strip() if of.resolution is not None else ""
    done = not _OPEN.search(resolution)
    title = tidy(people.without(row[of.title]))
    facts = [f"{of.names[of.kind]}: {tidy(row[of.kind])}"]
    if of.resolution is not None:
        facts.append(f"{of.names[of.resolution]}: {tidy(resolution) if done else 'none yet'}")
    values: dict[str, dict[str, None]] = {}  # “Component/s” can come several times
    for i in of.others:
        if value := people.without(row[i]):
            values.setdefault(of.names[i], {})[short(value, MOST_VALUE)] = None
    long = []
    for name, each in values.items():
        value = ", ".join(each)
        if len(value) <= 80 and "\n" not in value:
            facts.append(f"{name}: {value}")
        else:
            long.append(f"{name}: {value}")
    problem = short(people.without(row[of.text]), MOST_TEXT) if of.text is not None else ""
    texts = without_repeats([people.without(x) for x in comments], problem)
    said: list[str] = []
    room = MOST_SAID
    for x in reversed([x for x in dict.fromkeys(texts) if x]):
        if (room := room - len(x)) < 0:
            said.append(short(x, max(room + len(x), 200)))
            break
        said.append(x)
    parts = [" · ".join(facts), problem and f"Description: {problem}", *long]
    parts += [f"Comment: {x}" for x in reversed(said)]
    links = ticket_links.found_in(row[i] for i in of.linked)
    changes = [x for x in links if ticket_links.is_change(x)]
    for name, some in (("Change in the source code", changes), ("Links", links[len(changes) :])):
        if some:
            parts.append(f"{name}: {' '.join(some)}")
    own = [x for each in values.values() for x in each if len(x) > A_SENTENCE]
    size = len("".join([problem, *own, *said]).encode())
    fields = {"kind": tidy(row[of.kind]), "said": str(size)}
    if of.resolution is not None:
        fields["resolution"] = tidy(resolution) if done else ""
    if links:
        fields["links"] = " ".join(links)
    return title, [Piece(x) for x in parts if x], fields
