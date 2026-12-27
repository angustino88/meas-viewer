"""Tables that are already there: CSV files of the generators, and values in ARXML files."""

import csv
import io
import re
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from app.parsing.expression import integer
from app.parsing.modules import module_of
from app.parsing.source import SourceFile
from app.parsing.tables import Column, Row, Table
from app.parsing.values import Cell

_NUMBER = re.compile(r"-?\d+(\.\d+)?$")
_PREFIX = re.compile(r"^[A-Z][A-Za-z0-9]*")


def _cell(text: str) -> Cell | None:
    text = text.strip()
    if text in ("", "-"):
        return None
    if text.lower() in ("true", "false"):
        return {"r": text, "v": text.lower() == "true", "t": "bool"}
    if (value := integer(text)) is not None:
        return {"r": text, "v": value, "t": "int"}
    if _NUMBER.match(text):
        return {"r": text, "v": float(text) if "." in text else int(text), "t": "float"}
    return {"r": text, "v": text, "t": "text"}


def csv_table(file: SourceFile) -> Table | None:
    """With one line of names above, and the same number of values in each line after it."""
    module = module_of(file.path)
    lines = file.text.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if not module or not lines or lines[0].lstrip().startswith(("/*", "//")):
        return None
    delimiter = max(";,", key=lines[0].count)
    if lines[0].count(delimiter) < 2:
        return None
    names, *records = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    while names and not names[-1].strip():
        names.pop()
    symbol = PurePosixPath(file.path).stem
    rows = []
    for number, record in enumerate(records, 2):
        if not any(x.strip() for x in record):
            continue
        cells = [_cell(record[i]) if i < len(record) else None for i in range(len(names))]
        name = record[0].strip() if re.fullmatch(r"[A-Za-z_]\w*", record[0].strip()) else ""
        rows.append(Row(len(rows), name, number, cells))
    if not rows:
        return None
    columns = [Column(name.strip() or str(i), "header") for i, name in enumerate(names)]
    return Table(f"{module}.{symbol}", module, symbol, "report", "", file.path, 1, columns, rows)


def _tag(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2]


def _child(element: ElementTree.Element, name: str) -> ElementTree.Element | None:
    return next((x for x in element if _tag(x) == name), None)


def _text(element: ElementTree.Element, name: str) -> str:
    found = _child(element, name)
    return (found.text or "").strip() if found is not None else ""


def arxml_tables(path: Path, name: str) -> list[Table]:
    """One table for each kind of container in the ECUC values, with its parameters as columns.

    The file is read element by element, so the size does not matter. Python's reader opens no
    other files and no addresses that a file names.
    """
    kinds: dict[tuple[str, str], list[tuple[str, dict[str, list[Cell]]]]] = {}
    try:
        for _event, element in ElementTree.iterparse(path):
            if _tag(element) != "ECUC-MODULE-CONFIGURATION-VALUES":
                continue
            definition = _text(element, "DEFINITION-REF").rpartition("/")[2]
            module = module_of(f"{definition or _text(element, 'SHORT-NAME')}_x") or ""
            containers = _child(element, "CONTAINERS")
            for container in containers if containers is not None and module else ():
                _container(container, module, "", kinds)
            element.clear()
    except ElementTree.ParseError:
        return []
    tables = []
    for (module, kind), found in kinds.items():
        names: dict[str, None] = {}
        for _path, values in found:
            names |= dict.fromkeys(values)
        columns = [Column(_short(n, kind, module), "struct") for n in names]
        rows = []
        for index, (container_path, values) in enumerate(found):
            cells = [_joined(values.get(n, [])) for n in names]
            rows.append(Row(index, container_path, 0, cells))
        tables.append(Table(f"{module}.{kind}", module, kind, "arxml", "", name, 0, columns, rows))
    return tables


def _short(name: str, kind: str, module: str) -> str:
    for prefix in (kind, module):
        rest = name.removeprefix(prefix)
        if rest != name and _PREFIX.match(rest):
            return rest
    return name


def _joined(cells: list[Cell]) -> Cell | None:
    if len(cells) < 2:
        return cells[0] if cells else None
    text = "\n".join(c["r"] for c in cells)
    return {"r": text, "v": text, "t": "text"}


def _container(element, module: str, parent: str, kinds: dict) -> None:
    name = _text(element, "SHORT-NAME")
    kind = _text(element, "DEFINITION-REF").rpartition("/")[2] or _tag(element)
    path = f"{parent}/{name}" if parent else name
    values: dict[str, list[Cell]] = {}
    for part in element:
        tag = _tag(part)
        if tag == "PARAMETER-VALUES":
            for value in part:
                key = _text(value, "DEFINITION-REF").rpartition("/")[2]
                if key and (cell := _cell(_text(value, "VALUE"))):
                    values.setdefault(key, []).append(cell)
        elif tag == "REFERENCE-VALUES":
            for value in part:
                key = _text(value, "DEFINITION-REF").rpartition("/")[2]
                target = _text(value, "VALUE-REF")
                if key and target:
                    short = target.rpartition("/")[2]
                    values.setdefault(key, []).append({"r": short, "v": target, "t": "text"})
    kinds.setdefault((module, kind), []).append((path, values))
    subs = _child(element, "SUB-CONTAINERS")
    for sub in subs if subs is not None else ():
        _container(sub, module, path, kinds)
