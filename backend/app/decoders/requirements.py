"""Requirements in a table: Excel (.xlsx) or CSV, as the tools for requirements export them.

One row is one requirement. The names of the columns say which one has the ID, the title and the
text. All others become lines below the text, such as "Status: Approved". Only those with people
and dates are left out.
"""

import csv
import hashlib
import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from xml.etree import ElementTree

MOST_XML = 100_000_000  # bytes of an Excel file, when it is unpacked
MOST_ROWS = 50_000
MOST_COLUMNS = 200
HEAD = 20  # the names of the columns are in one of the first rows
LONG_ID = 100
LONG_VALUE = 100  # letters of a status
MOST_VALUES = 50  # different ones, else a column is no status
MOST_STATES = 30  # columns that can be a status
LONG_CHAPTER = 200
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# Without spaces and signs, in small letters. The first ones say it more clearly.
_IDS = (
    "requirementid", "reqid", "requirementsid", "objectidentifier", "requirementnumber",
    "requirementno", "reqno", "anforderungsid", "anforderungsnummer",
    "需求id", "需求编号", "要件id", "要件番号", "要求id",
    "workitemid", "issuekey", "identifier", "id", "uid", "kennung", "key",
    "编号", "番号", "objectid", "number", "nummer", "no", "nr",
)  # fmt: skip
_TEXTS = (
    "requirementtext", "objecttext", "primarytext", "requirementdescription", "anforderungstext",
    "requirement", "anforderung", "text", "description", "beschreibung", "statement", "content",
    "inhalt", "需求描述", "需求内容", "需求", "描述", "内容",
    "要件内容", "要求事項", "要件", "説明",
)  # fmt: skip
_TITLES = (
    "title", "titel", "name", "summary", "objectheading", "heading", "objectshorttext",
    "shorttext", "bezeichnung", "überschrift",
    "需求名称", "标题", "名称", "要件名", "件名", "タイトル",
)  # fmt: skip
_STATES = (
    "status", "requirementstatus", "reqstatus", "approvalstatus", "reviewstatus", "objectstatus",
    "state", "workflowstate", "zustand", "freigabestatus",
    "状态", "需求状态", "评审状态", "审批状态",
    "ステータス", "状態", "承認状態",
)  # fmt: skip
# What a status can mean for the assistant: it uses the requirement, it prefers others, or it leaves
# it out. What is not in these lists is for a person to say, see knowledge/requirement_status.py.
USED, DRAFT, REJECTED = "used", "draft", "rejected"
_REJECTED = re.compile(
    r"(?<!\bnot )(?<!\bnicht )(?<!\bnon.)\b(rejected|declined|obsolete|deprecated|superseded|"
    r"deleted|removed|withdrawn|cancell?ed|discarded|invalid|abgelehnt|verworfen|gelöscht|ungültig|"
    r"veraltet|obsolet|entfallen|entfällt|zurückgezogen|storniert)\b|"
    r"\b(not applicable|not valid|out of scope|won.?t do|nicht gültig)\b|"
    r"(?<![未不非])(拒绝|废弃|作废|废止|删除|取消|驳回|却下|廃止|削除|取り消し|不採用|破棄|撤回|否決)|"
    r"无效|無効|不适用",
    re.IGNORECASE,
)
_DRAFT = re.compile(
    r"^(new|neu|open|offen|新建|新規)$|\b(draft|proposed|proposal|in review|under review|to review|"
    r"in work|in progress|not approved|unapproved|not released|entwurf|vorschlag|vorgeschlagen|"
    r"in bearbeitung|in prüfung|nicht freigegeben)\b|"
    r"草稿|草案|编写中|评审中|审核中|待审|待评审|未批准|未审|未评审|ドラフト|下書き|作成中|検討中|"
    r"レビュー中|審査中|未承認|承認待ち",
    re.IGNORECASE,
)
_USED = re.compile(
    r"(?<!\bnot )(?<!\bnicht )(?<!\bnon.)(?<!\byet )(?<!\bbe )"
    r"(?<!\bpartly )(?<!\bpartially )(?<!\bteilweise )"
    r"\b(approved|accepted|agreed|released|valid|active|implemented|verified|confirmed|baselined|final|freigegeben|genehmigt|"
    r"akzeptiert|angenommen|gültig|aktiv|umgesetzt|bestätigt)\b|"
    r"(?<![未不非])(批准|已发布|有效|已确认|已实现|承認|有効|確定|リリース済|実装済)",
    re.IGNORECASE,
)
_LIKE_STATE = re.compile(
    r"stat(us|e)\b|zustand|maturity|reifegrad|lifecycle|状态|状態|ステータス", re.IGNORECASE
)
_LEFT_OUT = re.compile(
    r"author|owner|creat|modified|updated|assign|responsib|reviewer|approver|email|\bdate\b|"
    r"autor|erstell|geändert|verantwort|bearbeiter|作者|负责人|创建|修改|担当|作成|更新",
    re.IGNORECASE,
)


class InvalidTable(ValueError):
    """The message is for the user."""


@dataclass
class Requirement:
    id: str
    text: str
    more: list[str] = field(default_factory=list)  # its other columns
    fields: dict[str, str] = field(default_factory=dict)  # of the columns that can be a status

    def told(self) -> str:
        return "\n".join(x for x in (self.text, *self.more) if x)


@dataclass
class Table:
    requirements: list[Requirement]
    columns: list[str]  # that can be a status
    header: str  # the same for files with the same names of columns


Rows = list[list[list[str]]]  # of each sheet its rows, each with its cells


def rows_of(filename: str, content: bytes, text: str = "") -> Rows:
    """`text`: of a CSV file"""
    return _csv(text) if filename.lower().endswith(".csv") else _xlsx(content)


def read(filename: str, content: bytes, text: str = "") -> Table:
    return of_rows(rows_of(filename, content, text))


def of_rows(tables: Rows) -> Table:
    names: dict[str, None] = {}
    found = [x for table in tables for x in _of_table(table, names)]
    if not found:
        raise InvalidTable(
            "No requirements were found in this table. The first row needs the names of the "
            "columns, with one for the ID, such as “ID”, and one for the text, such as "
            "“Description”."
        )
    header = "\n".join(sorted(names)).encode()
    return Table(found, _only_states(found), hashlib.sha256(header).hexdigest())


# ---------------------------------------------------------------- which column is what


def plain(name: str) -> str:
    return re.sub(r"[\W_]+", "", name).casefold()


def _column(names: list[str], wanted: tuple[str, ...]) -> int | None:
    there = {x: i for i, x in reversed(list(enumerate(map(plain, names)))) if x}
    return next((there[x] for x in wanted if x in there), None)


def tidy(value: str) -> str:
    return " ".join(value.split())


def meaning_of(status: str) -> str | None:
    """USED, DRAFT or REJECTED. None: it is in no list, such as “30” or “Not agreed”, whose meaning
    is different in each project."""
    status = tidy(status.replace("_", " "))
    of = ((REJECTED, _REJECTED), (DRAFT, _DRAFT), (USED, _USED))
    return next((meaning for meaning, words in of if words.search(status)), None)


def named_status(columns: Iterable[str]) -> str | None:
    """The column whose name says that it is the status"""
    there = {plain(x): x for x in reversed(list(columns))}
    return next((there[x] for x in _STATES if x in there), None)


def like_status(columns: Mapping[str, Counter[str]]) -> str | None:
    """The column that a person probably wants, when no name is one of the usual ones. It is only
    proposed, because it can also be the status of a test or of a supplier."""

    def points(name: str) -> float:
        values = columns[name]
        known = sum(n for x, n in values.items() if meaning_of(x))
        return known / max(values.total(), 1) + (0.5 if _LIKE_STATE.search(name) else 0)

    best = max(columns, key=points, default=None)
    return best if best is not None and points(best) >= 0.5 else None


def _first_of(told: list[tuple[str, str]]) -> dict[str, str]:
    """A table can have two columns of the same name"""
    fields: dict[str, str] = {}
    for name, value in told:
        fields.setdefault(name, value)
    return fields


def _only_states(found: list[Requirement]) -> list[str]:
    """Of the columns, those with the same few short values again and again. The others are removed
    from the requirements."""
    values: dict[str, set[str]] = {}
    names: dict[str, str] = {}  # “Status” and “status” of two sheets are the same
    for x in found:
        x.fields = {names.setdefault(plain(k), k): tidy(v) for k, v in x.fields.items()}
        for name, value in x.fields.items():
            values.setdefault(name, set()).add(value)
    named = named_status(values)
    kept = [
        name for name, of in values.items()
        if name == named or (len(of) <= MOST_VALUES and max(map(len, of)) <= LONG_VALUE)
    ][:MOST_STATES]  # fmt: skip
    if named and named not in kept:
        kept[-1] = named
    for x in found:
        x.fields = {k: x.fields[k][:LONG_VALUE] for k in kept if k in x.fields}
    return kept


def _of_table(rows: list[list[str]], seen: dict[str, None]) -> list[Requirement]:
    """Nothing if this is no table of requirements, such as a sheet with the history"""
    for i, row in enumerate(rows[:HEAD]):
        number = _column(row, _IDS)
        said, title = _column(row, _TEXTS), _column(row, _TITLES)
        if number is not None and (said is not None or title is not None):
            seen |= dict.fromkeys(filter(None, map(plain, row)))
            return _requirements(rows[i + 1 :], row, number, said, title)
    return []


def _requirements(
    rows: list[list[str]], names: list[str], number: int, said: int | None, title: int | None
) -> list[Requirement]:
    found: list[Requirement] = []
    chapter = ""
    others = [
        (i, " ".join(x.split())) for i, x in enumerate(names)
        if x.strip() and i not in (number, said, title) and not _LEFT_OUT.search(x)
    ]  # fmt: skip

    def cell(row: list[str], i: int | None) -> str:
        return row[i].strip() if i is not None and i < len(row) else ""

    for row in rows:
        text = "\n".join(dict.fromkeys(x for i in (title, said) if (x := cell(row, i))))
        if not (name := " ".join(cell(row, number).split())[:LONG_ID]):
            if text and (len(text) <= LONG_CHAPTER or not found):  # a heading between them
                chapter = " ".join(text.split())[:LONG_CHAPTER]
            elif text:  # the text above goes on
                found[-1].text += f"\n{text}"
            continue
        if not text:
            continue
        told = [(column, x) for i, column in others if (x := cell(row, i))]
        more = [f"{column}: {x}" for column, x in told]
        if chapter:
            more.insert(0, f"Chapter: {chapter}")
        found.append(Requirement(name, text, more, _first_of(told)))
    return found


# ---------------------------------------------------------------- the files


def _csv(text: str) -> list[list[list[str]]]:
    first = next((x for x in text.splitlines() if x.strip()), "")
    if m := re.fullmatch(r"sep=(.)", first.strip()):  # Excel writes and understands it
        text, mark = text.split(first, 1)[1], m[1]
    else:
        mark = max(";,\t|", key=first.count)
    try:
        rows = []
        for row in csv.reader(io.StringIO(text.lstrip("\r\n"), newline=""), delimiter=mark):
            rows.append(row[:MOST_COLUMNS])
            _check_rows(len(rows))
    except csv.Error as e:
        raise InvalidTable("This CSV file is damaged and cannot be read.") from e
    return [rows]


def _check_rows(count: int) -> None:
    if count > MOST_ROWS:
        raise InvalidTable(f"A table can have {MOST_ROWS:,} rows. Split it first.")


def _xlsx(content: bytes) -> list[list[list[str]]]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            parts = _Parts(z)
            texts = [_said(x) for x in parts.root("xl/sharedStrings.xml", needed=False)]
            links = {
                x.get("Id"): x.get("Target", "")
                for x in parts.root("xl/_rels/workbook.xml.rels")
            }  # fmt: skip
            tables = []
            for x in parts.root("xl/workbook.xml").iter(f"{_MAIN}sheet"):
                target = links.get(x.get(_LINK), "")
                path = target[1:] if target.startswith("/") else f"xl/{target}"
                if "worksheets/" in path:  # and no chart
                    tables.append(list(_rows(parts.root(path), texts)))
            return tables
    except (zipfile.BadZipFile, KeyError, IndexError, ValueError, ElementTree.ParseError,
            NotImplementedError, RuntimeError, OSError, EOFError) as e:  # fmt: skip
        if isinstance(e, InvalidTable):
            raise
        raise InvalidTable("This Excel file is damaged, or has a password.") from e


class _Parts:
    """The files in it, together only up to a size"""

    def __init__(self, z: zipfile.ZipFile):
        self.z, self.left = z, MOST_XML

    def root(self, path: str, needed: bool = True) -> ElementTree.Element:
        if not needed and path not in self.z.namelist():
            return ElementTree.Element("none")
        with self.z.open(path) as f:
            xml = f.read(self.left + 1)
        self.left -= len(xml)
        if self.left < 0:
            raise InvalidTable("This Excel file is too large. Split it first.")
        if b"<!DOCTYPE" in xml:  # Excel never writes one, and it could define entities
            raise InvalidTable("This Excel file is damaged, or has a password.")
        return ElementTree.fromstring(xml)


def _said(x: ElementTree.Element) -> str:
    """Of a text with parts in several fonts. How a Japanese word is read is not a part of it."""
    parts = [y for y in x if y.tag in (f"{_MAIN}t", f"{_MAIN}r")]
    text = "".join(t.text or "" for y in parts for t in y.iter(f"{_MAIN}t"))
    return text.replace("\0", "").replace("_x000D_", "")


def _rows(sheet: ElementTree.Element, texts: list[str]) -> Iterator[list[str]]:
    for count, row in enumerate(sheet.iter(f"{_MAIN}row"), 1):
        _check_rows(count)
        cells: list[str] = []
        for c in row.iter(f"{_MAIN}c"):
            at = _place(c.get("r", "")) if c.get("r") else len(cells)
            if at < MOST_COLUMNS:
                cells += [""] * (at + 1 - len(cells))
                cells[at] = _value(c, texts)
        yield cells


def _place(name: str) -> int:
    """C5 is in column 2, from 0 on."""
    n = 0
    for letter in re.match(r"[A-Z]*", name)[0]:
        n = 26 * n + ord(letter) - 64
    return n - 1


def _value(c: ElementTree.Element, texts: list[str]) -> str:
    kind = c.get("t", "n")
    if kind == "inlineStr":
        inside = c.find(f"{_MAIN}is")
        return "" if inside is None else _said(inside)
    v = c.find(f"{_MAIN}v")
    text = (v.text or "") if v is not None else ""
    if kind == "s":
        return texts[int(text)] if text else ""
    if kind == "b":
        return {"1": "Yes", "0": "No"}.get(text, text)
    if kind == "e":  # an error in a formula
        return ""
    if kind == "n" and text:  # 0.30000000000000004 was written as 0.3
        return f"{float(text):.15g}"
    return text
