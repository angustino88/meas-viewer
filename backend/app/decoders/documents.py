"""The text of a document: PDF, Word, Markdown and plain text, or a table of requirements. Pictures
in it are not read."""

import io
import re
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.decoders import requirements

TABLES = (".xlsx", ".csv")
EXTENSIONS = (".pdf", ".docx", ".md", ".txt", *TABLES)
ONLY = "Only PDF, Word (.docx), Markdown, text, Excel (.xlsx) and CSV files are supported."
MOST_PAGES = 5000
MOST_SECONDS = 600  # for a PDF. A page usually takes some milliseconds
MOST_XML = 50_000_000  # bytes of the text of a Word file, when it is unpacked
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class InvalidDocument(ValueError):
    """The message is for the user."""


@dataclass
class Piece:
    """A paragraph, or a heading for those that follow."""

    text: str
    page: int | None = None
    heading: bool = False
    # Of the requirement below this heading: its columns that can be a status. Of a ticket: what
    # knowledge/ticket_groups.py has to know
    fields: dict[str, str] | None = None


@dataclass
class Document:
    pieces: list[Piece]
    pages: int | None = None
    # With requirements. The heading of each piece is its ID
    table: requirements.Table | None = None
    # Of an export of Jira: how many tickets, and those with a resolution. None: it does not say it
    tickets: int = 0
    solved: int | None = 0


def no_other(tables: requirements.Rows) -> None:
    return None


def read(
    filename: str, content: bytes, other: Callable[[requirements.Rows], Document | None] = no_other
) -> Document:
    """`other`: reads a table that has no requirements, or says None"""
    name = filename.lower()
    if name.endswith(".pdf"):
        found = _pdf(content)
    elif name.endswith(".docx"):
        found = _docx(content)
    elif name.endswith((".md", ".txt")):
        found = _text(content, name.endswith(".md"))
    elif name.endswith(TABLES):
        found = _table(name, content, other)
    else:
        raise InvalidDocument(ONLY)
    found.pieces = [x for x in found.pieces if x.text]
    if not any(re.search(r"\w", x.text) for x in found.pieces):
        raise InvalidDocument(
            "This file has no text that can be read. A scanned document only has pictures of "
            "its pages: run a text recognition (OCR) over it first."
        )
    return found


def _paragraphs(text: str) -> list[str]:
    # PostgreSQL cannot store the character 0, which some PDF files have in their texts.
    parts = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\0", ""))
    return [x for part in parts if (x := part.strip())]


def _pdf(content: bytes) -> Document:
    until = time.monotonic() + MOST_SECONDS
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise InvalidDocument("This PDF needs a password. Save it without one first.")
        if (pages := len(reader.pages)) > MOST_PAGES:
            raise InvalidDocument(f"A document can have {MOST_PAGES:,} pages. Split it first.")
        pieces = []
        for number, page in enumerate(reader.pages, 1):
            pieces += [Piece(x, number) for x in _paragraphs(page.extract_text())]
            if time.monotonic() > until:
                raise InvalidDocument("This PDF takes too long to read. Split it first.")
        return Document(pieces, pages)
    except InvalidDocument:
        raise
    # A damaged file can fail in many ways, not only with the errors of the library.
    except (PyPdfError, ArithmeticError, AttributeError, LookupError, OSError, RecursionError,
            TypeError, ValueError, NotImplementedError) as e:  # fmt: skip
        raise InvalidDocument("This PDF is damaged and cannot be read.") from e


def _docx(content: bytes) -> Document:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z, z.open("word/document.xml") as f:
            xml = f.read(MOST_XML + 1)
        if len(xml) > MOST_XML:
            raise InvalidDocument("This document is too long. Split it first.")
        if b"<!DOCTYPE" in xml:  # Word never writes one, and it could define entities
            raise InvalidDocument("This Word file is damaged and cannot be read.")
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, NotImplementedError,
            RuntimeError, OSError, EOFError) as e:  # fmt: skip
        raise InvalidDocument("This Word file is damaged and cannot be read.") from e
    pieces = []
    body = root.find(f"{_W}body")
    for x in body if body is not None else ():
        if x.tag == f"{_W}tbl":
            rows = (
                " | ".join(" ".join(filter(None, map(_said, c.iter(f"{_W}p")))) for c in row)
                for row in ([*r.iter(f"{_W}tc")] for r in x.iter(f"{_W}tr"))
            )
            pieces.append(Piece("\n".join(row for row in rows if row.strip(" |"))))
        else:
            for p in x.iter(f"{_W}p"):
                style = p.find(f"{_W}pPr/{_W}pStyle")
                name = (style.get(f"{_W}val") or "") if style is not None else ""
                # In a German Word, the style is "berschrift1".
                pieces.append(
                    Piece(_said(p), heading=bool(re.match(r"(?i)heading|title|.?berschrift", name)))
                )
    return Document(pieces)


def _said(p: ElementTree.Element) -> str:
    texts = {f"{_W}tab": " ", f"{_W}br": "\n"}
    said = (x.text or "" if x.tag == f"{_W}t" else texts.get(x.tag, "") for x in p.iter())
    return "".join(said).strip()


def _table(
    name: str, content: bytes, other: Callable[[requirements.Rows], Document | None]
) -> Document:
    try:
        text = _decoded(content) if name.endswith(".csv") else ""
        tables = requirements.rows_of(name, content, text)
        if of_others := other(tables):
            return of_others
        found = requirements.of_rows(tables)
    except requirements.InvalidTable as e:
        raise InvalidDocument(str(e)) from e
    pieces = []
    for x in found.requirements:
        pieces += [Piece(x.id, heading=True, fields=x.fields), Piece(x.told())]
    return Document(pieces, table=found)


def _decoded(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", "replace").replace("\0", "")
    try:
        return content.decode("utf-8-sig").replace("\0", "")
    except UnicodeDecodeError:
        return content.decode("cp1252", "replace").replace("\0", "")


def _text(content: bytes, markdown: bool) -> Document:
    pieces = []
    for paragraph in _paragraphs(_decoded(content)):
        lines = paragraph.split("\n")
        while markdown and lines and (m := re.match(r"#{1,6}\s+(.+)", lines[0])):
            pieces.append(Piece(m[1].strip(" #"), heading=True))
            del lines[0]
        pieces.append(Piece("\n".join(lines).strip()))
    return Document(pieces)
