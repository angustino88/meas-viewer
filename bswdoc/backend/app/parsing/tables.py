"""One table for each array, struct and table in a macro."""

import re
from collections import Counter
from dataclasses import dataclass, field

from app.parsing.initialiser import Node, initialiser
from app.parsing.source import Macro
from app.parsing.structs import Field, Types
from app.parsing.values import Cell, Values, packed

WIDEST_LIST = 40  # a longer { ... } inside a row stays one cell

_WORD = r"[A-Za-z_]\w*"
# What the generators write next to a row. The first group with a name counts.
_ROW_NAMES = [
    re.compile(rf"^(?:ID|Index|Idx)\s*:?\s*(?P<index>\d+)\s*/\s*(?P<name>{_WORD})$", re.I),
    re.compile(rf"NVRAM block (?P<name>{_WORD}) \(NvM block ID: (?P<index>\d+)", re.I),
    re.compile(rf"^(?P<index>\d+)\s*:\s*(?P<name>{_WORD})$"),
    re.compile(rf"^\((?P<index>\d+)\)\s+(?P<name>{_WORD})$"),
    re.compile(
        r"^Index\s*:?\s*(?P<index>\d+)\s+Src(?:Pdu)?\s*:\s*(?P<name>\S+)"
        r"(?:\s+Dest(?:Pdu)?\s*:\s*(?P<more>\S+))?$",
        re.I,
    ),
    re.compile(rf"^(?:I-?Pdu|Pdu|Signal|Block|Event)\s*:\s*(?P<name>{_WORD})$", re.I),
    re.compile(rf"^Handle Id\s*:\s*(?:ComConf_ComSignal_)?(?P<name>{_WORD})$", re.I),
    re.compile(rf"^Start Index of .*?(?P<index>\d+)\s*\((?P<name>{_WORD})\)$", re.I),
    re.compile(rf"^(?P<name>{_WORD}) (?P<index>\d+)$"),
    re.compile(rf"^(?P<name>{_WORD}) \d+ - \d+$"),
    re.compile(rf"^(?P<name>{_WORD})$"),
]
_NOISE = re.compile(r"\bRULE\b|VIOLATION|^\(?\d*\)?$|^Variant\s*:", re.I)
_LAST = re.compile(r"invalid entry|break the loop|end of (list|table)", re.I)
_SCALARS = re.compile(r"^(u|s)?int(8|16|32|64)?(_least)?$|^(boolean|char|float\w*)$|\*$")


@dataclass(slots=True)
class Row:
    index: int
    name: str
    line: int
    cells: list[Cell | None]
    more: str = ""  # a second name, such as the destination of a route
    kind: str = ""  # "dummy": not used, "last": only ends the table
    array: str = ""  # if the table has several arrays
    said: int | None = None  # the index in the comment


@dataclass(slots=True)
class Column:
    name: str
    source: str  # where the name is from: struct, comment, header, bits, position
    note: str = ""


@dataclass(slots=True)
class Table:
    id: str
    module: str
    symbol: str
    kind: str  # array, struct, macro, report, arxml, view
    ctype: str
    file: str
    line: int
    columns: list[Column]
    rows: list[Row]
    dims: list[str] = field(default_factory=list)
    title: str = ""
    problems: list[str] = field(default_factory=list)
    arrays: dict[str, int] = field(default_factory=dict)  # first row of each array

    def column(self, *patterns: str) -> int | None:
        """The first column whose name has one of these, the first pattern first."""
        for pattern in patterns:
            wanted = re.compile(pattern, re.I)
            for index, column in enumerate(self.columns):
                if wanted.search(column.name):
                    return index
        return None

    def array_length(self, symbol: str) -> int:
        starts = sorted(self.arrays.values())
        start = self.arrays[symbol]
        after = [s for s in starts if s > start]
        return (after[0] if after else len(self.rows)) - start


class Builder:
    """Makes tables from the declarations of one file."""

    def __init__(
        self,
        values: Values,
        types: Types,
        bits: dict[tuple[str, str], list[tuple[int, int, str]]],
    ):
        self.values, self.types, self.bits = values, types, bits

    def table(
        self, module: str, symbol: str, ctype: str, dims: list[str], value: Node, above: list[str],
        file: str, line: int, kind: str = "",
    ) -> Table | None:  # fmt: skip
        value = self._expanded(value)
        if value.items is None:
            return None
        items = [self._expanded(item) for item in value.items]
        if not dims and kind == "macro" and _looks_like_rows(items):
            dims = [""]
        rows, labels = [value], [""]
        if dims:
            rows, labels = items, [""] * len(items)
            for _ in dims[1:]:
                if not any(row.items is not None for row in rows):
                    break
                labels = [
                    f"{label}[{i}]"
                    for i, row in enumerate(rows)
                    for label in [labels[i]]
                    for _ in row.items or [row]
                ]
                rows = [self._expanded(x) for row in rows for x in row.items or [row]]
        table = Table(
            f"{module}.{symbol}", module, symbol, kind or ("array" if dims else "struct"),
            ctype, file, line, [], [], dims, arrays={symbol: 0},
        )  # fmt: skip
        found = [self._row(i, row, label) for i, (row, label) in enumerate(zip(rows, labels))]
        lists = [row for row in rows if row.items is not None]
        if lists and len(lists) * 2 >= len(rows):
            self._fill(table, rows, found, above + value.head + (rows[0].lead if rows else []))
        else:
            column = Column("value", "position")
            table.columns = [column]
            for row, node in zip(found, rows, strict=True):
                row.cells = [self.values.cell(node)]
            self._unpack(table, 0, rows, found, symbol, "value")
        table.rows = found
        wrong = sum(r.said is not None and r.said != r.index for r in found)
        # Some tables count from 1, or number the rows of several arrays together
        shifts = {r.said - r.index for r in found if r.said is not None}
        if wrong and len(shifts) > 1:
            table.problems.append(
                f"{wrong} rows have another index in their comment than their position"
            )
        return table

    def _expanded(self, node: Node) -> Node:
        """A macro that is a whole { ... } in the place of a value."""
        if node.items is not None or not re.fullmatch(r"\w+", node.text):
            return node
        macro = self.values.evaluator.macro(node.text)
        if macro is None or macro.params is not None or not macro.body.startswith("{"):
            return node
        inner = initialiser(macro.raw, macro.line)
        return Node(node.line, node.text, inner.items, inner.head, node.lead, node.trail)

    def _row(self, index: int, node: Node, label: str) -> Row:
        row = Row(index, "", node.line, [])
        inner = node.items or []
        notes = [*reversed(node.lead), *node.trail, *node.head]
        for item in inner[:4]:  # the name can be at one of the first fields
            notes += [n for n in item.lead + item.trail if ":" in n]
        for note in notes:
            if _LAST.search(note):
                row.kind = "last"
            if "RULE" in note and index == 0:
                row.kind = "dummy"
        for note in notes:
            if _NOISE.search(note):
                continue
            for pattern in _ROW_NAMES:
                if match := pattern.search(note):
                    groups = match.groupdict()
                    row.name = groups["name"]
                    row.more = groups.get("more") or ""
                    if groups.get("index"):
                        row.said = int(groups["index"])
                    break
            if row.name:
                break
        if node.text and node.items is not None and not row.name:
            row.name = node.text
        if label:
            row.name = f"{label} {row.name}".strip()
        return row

    def _fill(self, table: Table, rows: list[Node], found: list[Row], above: list[str]) -> None:
        fields = self.types.fields(table.ctype)
        nodes: list[Node | None] = list(rows)
        self._spread(table, nodes, found, fields, "", above, 0)
        for row in found:
            if row.index == 0 and len(table.columns) > 1 and not row.kind:
                filled = [c for c in row.cells if c is not None]
                if len(filled) == 1 and filled[0].get("v") == 0 and len(found) > 1:
                    row.kind = "dummy"

    def _spread(
        self, table: Table, nodes: list[Node | None], found: list[Row],
        fields: list[Field] | None, prefix: str, above: list[str], depth: int,
    ) -> None:  # fmt: skip
        """One column for each position in the lists, and more for lists inside them."""
        widths = Counter(len(n.items) for n in nodes if n is not None and n.items is not None)
        width = max(widths, default=0)
        # One value for all, as in { 0 }, is a short way to write zeros
        if fields is not None and width > 1 and len(fields) != width:
            name = f"{table.ctype}{'.' + prefix if prefix else ''}"
            table.problems.append(
                f"{name} has {len(fields)} fields, but the rows have {width} values"
            )
            if width > len(fields):
                fields = None
        header = None if fields or depth else _from_header(above, width)
        used: set[str] = set()
        for position in range(width):
            column: list[Node | None] = []
            for node in nodes:
                if node is None:
                    column.append(None)
                elif node.items is None:  # a value where the others have a list
                    column.append(node if position == 0 else None)
                else:
                    items = node.items
                    column.append(items[position] if position < len(items) else None)
            known = fields[position] if fields else None
            if known:
                name, source, note = known.name, "struct", known.note
            elif label := _from_comments(column):
                name, source, note = label, "comment", ""
            elif header:
                name, source, note = header[position], "header", ""
            else:
                name, source, note = str(position), "position", ""
            if name in used:
                name = f"{name} ({position})"
            used.add(name)
            path = f"{prefix}.{name}" if prefix else name
            inner = known.fields or self.types.fields(known.ctype) if known else None
            if known and known.dims:
                inner = None
            if self._is_spread(column, inner):
                self._spread(table, column, found, inner, path, [], depth + 1)
                continue
            table.columns.append(Column(path, source, note))
            for row, node in zip(found, column, strict=True):
                row.cells.append(self.values.cell(node) if node is not None else None)
            self._unpack(table, len(table.columns) - 1, column, found, table.symbol, name)

    @staticmethod
    def _is_spread(column: list[Node | None], fields: list[Field] | None) -> bool:
        lists = [n.items for n in column if n is not None and n.items is not None]
        if not lists or max(map(len, lists)) > WIDEST_LIST:
            return False
        if fields:
            return True
        # A list of plain numbers, such as a MAC address, is one value
        return any(x.items is not None or x.lead or x.trail for items in lists for x in items)

    def _unpack(
        self, table: Table, index: int, column: list[Node | None], found: list[Row],
        symbol: str, name: str,
    ) -> None:  # fmt: skip
        """Several values in the bits of one number get a column each."""
        parts = [packed(n.text) if n is not None and n.items is None else None for n in column]
        layout: dict[int, int] = {}
        for part in parts:
            for position, width, _value in part or ():
                layout[position] = max(width, layout.get(position, 0))
        names = {position: text for position, _, text in self.bits.get((symbol, name), ())}
        for position in sorted(layout):
            width = layout[position]
            text = names.get(position) or f"bits {position}..{position + width - 1}"
            table.columns.append(Column(f"{table.columns[index].name}.{text}", "bits"))
            for row, node, part in zip(found, column, parts, strict=True):
                match = next((v for p, _, v in part or () if p == position), None)
                if match is None or node is None:
                    row.cells.append(None)
                    continue
                row.cells.append(self.values.of(match, node.line))


def _looks_like_rows(items: list[Node]) -> bool:
    lists = sum(item.items is not None for item in items)
    return lists * 2 > len(items) or (lists == 0 and len(items) > 1)


def _label(note: str) -> str:
    note = re.sub(r"^\(\d+\)\s*", "", note).strip()
    if _NOISE.search(note) or not re.search("[A-Za-z]", note):
        return ""
    name = re.split(r"\s+-\s+|\s*:\s", note)[0]
    note = name if re.fullmatch(r"\w+", name) else note
    return note if len(note) <= 60 else ""


def _from_comments(column: list[Node | None]) -> str:
    """A comment is the name of the field if most of the rows have the same one."""
    seen: Counter[str] = Counter()
    rows = 0
    for node in column:
        if node is None:
            continue
        rows += 1
        labels = [label for note in node.lead + node.trail if (label := _label(note))]
        if labels:
            seen[labels[-1]] += 1
    if not seen:
        return ""
    label, count = seen.most_common(1)[0]
    return label if count * 2 > rows else ""


def _from_header(above: list[str], width: int) -> list[str] | None:
    """The names of all columns in one comment above the table."""
    if width < 2:
        return None
    for note in reversed(above):
        for parts in (re.split(r"\s*[,|;]\s*", note.strip(" ,|;{}")), note.split()):
            if len(parts) == width and all(re.search("[A-Za-z]", p) for p in parts):
                return parts
    return None


def macro_table(builder: Builder, macro: Macro, module: str) -> Table | None:
    node = initialiser(macro.raw, macro.line)
    if not node.items or (len(node.items) == 1 and node.items[0].items is None):
        return None
    return builder.table(module, macro.name, "", [], node, [], macro.file, macro.line, "macro")


def grouped(tables: list[Table]) -> list[Table]:
    """Many small arrays of the same type, such as one for each DID, become one table."""
    groups: dict[tuple, list[Table]] = {}
    for table in tables:
        stem = re.sub(r"\d+", "#", table.symbol) if _SCALARS.search(table.ctype) else ""
        key = (table.module, table.kind == "macro", table.ctype or table.symbol, stem)
        key += tuple(c.name for c in table.columns)
        groups.setdefault(key, []).append(table)
    result = []
    for group in groups.values():
        if len(group) < 4 or sum(len(t.rows) for t in group) > 40 * len(group):
            result += group
            continue
        first = group[0]
        name = first.ctype if not _SCALARS.search(first.ctype) else _stem(group)
        merged = Table(
            f"{first.module}.{name}", first.module, name, first.kind, first.ctype, first.file,
            first.line, first.columns, [], title=f"{len(group)} arrays",
        )  # fmt: skip
        for table in group:
            merged.arrays[table.symbol] = len(merged.rows)
            merged.problems += table.problems
            for row in table.rows:
                row.array = table.symbol
                merged.rows.append(row)
        result.append(merged)
    return result


def _stem(group: list[Table]) -> str:
    return re.sub(r"\d+", "n", group[0].symbol)
