"""Requirements in a table: Excel (.xlsx) or CSV, as the tools for requirements export them.

One row is one requirement. The names of the columns say which one has the ID, the title and the
text. All others become lines below the text, such as "Status: Approved". Only those with people
and dates are left out.
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from xml.etree import ElementTree

MOST_XML = 100_000_000  # bytes of an Excel file, when it is unpacked
MOST_ROWS = 50_000
MOST_COLUMNS = 200
HEAD = 20  # the names of the columns are in one of the first rows
LONG_ID = 100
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

    def told(self) -> str:
        return "\n".join(x for x in (self.text, *self.more) if x)


def read(filename: str, content: bytes, text: str = "") -> list[Requirement]:
    """`text`: of a CSV file"""
    tables = _csv(text) if filename.lower().endswith(".csv") else _xlsx(content)
    found = [x for table in tables for x in _of_table(table)]
    if not found:
        raise InvalidTable(
            "No requirements were found in this table. The first row needs the names of the "
            "columns, with one for the ID, such as “ID”, and one for the text, such as "
            "“Description”."
        )
    return found


# ---------------------------------------------------------------- which column is what


def _plain(name: str) -> str:
    return re.sub(r"[\W_]+", "", name).casefold()


def _column(names: list[str], wanted: tuple[str, ...]) -> int | None:
    there = {x: i for i, x in reversed(list(enumerate(map(_plain, names)))) if x}
    return next((there[x] for x in wanted if x in there), None)


def _of_table(rows: list[list[str]]) -> list[Requirement]:
    """Nothing if this is no table of requirements, such as a sheet with the history"""
    for i, row in enumerate(rows[:HEAD]):
        number = _column(row, _IDS)
        said, title = _column(row, _TEXTS), _column(row, _TITLES)
        if number is not None and (said is not None or title is not None):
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
        more = [f"{column}: {x}" for i, column in others if (x := cell(row, i))]
        found.append(Requirement(name, text, ([f"Chapter: {chapter}"] if chapter else []) + more))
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
