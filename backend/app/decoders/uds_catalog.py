"""Names, units and texts for the diagnostics of an ECU, from files of the user.

A message says neither what its data mean nor how long they are. Only such a file knows it. Each
format has a reader that makes a `Description`; everything else only knows the `Catalog`.
"""

import codecs
import csv
import io
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

COLUMNS = ("type", "id", "ecu", "name", "length", "factor", "offset", "unit", "signed")
NEEDED = COLUMNS[:2] + ("name",)
MOST_BYTES = 10_000_000
MOST_LINES = 200_000
MOST_NAME = 300
MOST_UNIT = 30
LONGEST_NUMBER = 8  # bytes
LONGEST = 4095
ERRORS = 5  # that are named in one answer
DIGITS = 10  # of a value with decimals


class InvalidDescription(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Part:
    """A value in the data of an identifier. Its first byte is the highest one."""

    name: str
    length: int | None  # None: up to the end
    number: bool = False
    factor: Decimal = Decimal(1)
    offset: Decimal = Decimal(0)
    unit: str = ""
    signed: bool = False

    def value(self, data: bytes) -> str:
        """Of a number."""
        x = int.from_bytes(data, signed=self.signed) * self.factor + self.offset
        if x != x.to_integral_value():
            x = x.quantize(Decimal(1).scaleb(min(x.adjusted() - DIGITS + 1, 0)))
        text = f"{x:f}"
        text = text.rstrip("0").rstrip(".") if "." in text else text
        return f"{'0' if text == '-0' else text} {self.unit}".rstrip()


# Each key begins with the CAN identifier of an ECU, or None for all of them.
Ecu = int | None


@dataclass(slots=True)
class Description:
    dids: dict[tuple[Ecu, int], tuple[Part, ...]] = field(default_factory=dict)
    dtcs: dict[tuple[Ecu, int], str] = field(default_factory=dict)
    # Without the failure type, such as P0301. The number has no last byte.
    families: dict[tuple[Ecu, int], str] = field(default_factory=dict)

    @property
    def ecus(self) -> list[int]:
        keys = {k[0] for x in (self.dids, self.dtcs, self.families) for k in x}
        return sorted(k for k in keys if k is not None)


@dataclass(slots=True)
class Names:
    """What is known about one ECU."""

    dids: dict[int, tuple[Part, ...]] = field(default_factory=dict)
    dtcs: dict[int, str] = field(default_factory=dict)
    families: dict[int, str] = field(default_factory=dict)

    def identifier(self, did: int) -> str:
        names = [p.name for p in self.dids.get(did, ())]
        return ", ".join(names[:3]) + (" …" if len(names) > 3 else "")

    def length(self, did: int) -> int | None:
        """Of all data of an identifier, if it is known."""
        sizes = [p.length for p in self.dids.get(did, ())]
        return sum(x or 0 for x in sizes) if sizes and None not in sizes else None

    def dtc(self, number: int) -> str:
        return self.dtcs.get(number) or self.families.get(number >> 8, "")


UNNAMED = Names()


class Catalog:
    def __init__(self, files: Sequence[Description] = ()):
        """What is said for one ECU goes before what is said for all, then the last file wins."""
        self.files = files
        self._names: dict[frozenset[int], Names] = {}

    def names(self, ecu: Collection[int]) -> Names:
        """`ecu`: its CAN identifiers, that of the requests and that of the responses."""
        key = frozenset(ecu)
        if key not in self._names:
            self._names[key] = Names(
                *(
                    {
                        number: x
                        for general in (True, False)
                        for file in self.files
                        for (who, number), x in getattr(file, kind).items()
                        if (who is None if general else who in key)
                    }
                    for kind in ("dids", "dtcs", "families")
                )
            )
        return self._names[key]


# ---------------------------------------------------------------- CSV

_DTC = re.compile(r"([PCBU])([0-3][0-9A-F]{3})(?:-?([0-9A-F]{2}))?")
_HEX = re.compile(r"(?:0X)?([0-9A-F]+)")
_YES, _NO = {"yes", "y", "true", "1", "x", "signed"}, {"", "no", "n", "false", "0", "unsigned"}


class _Wrong(Exception):
    pass


def read_csv(content: bytes) -> Description:
    """A line for each value of an identifier, and for each DTC. The columns can be in any order.

    Several lines with the same DID are the values in it, one after the other. Lines without a
    name are left out, so that not everything in a file from `starting_file` must be filled in.
    """
    if len(content) > MOST_BYTES:
        raise InvalidDescription("This file is too large. 10 MB are possible.")
    text = _text(content)
    lines = text.splitlines(keepends=True)
    first = next((line for line in lines if line.strip() and not _is_comment(line)), "")
    mark = max(";,\t", key=first.count)
    result = Description()
    errors: list[str] = []
    unnamed: set[tuple[Ecu, int]] = set()
    header: list[str] | None = None
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=mark)
    try:
        for cells in reader:
            if not any(x.strip() for x in cells) or _is_comment(cells[0]):
                continue
            if header is None:
                header = _header(cells)
                continue
            if reader.line_num > MOST_LINES:
                raise InvalidDescription(f"This file has more than {MOST_LINES:,} lines.")
            row = dict.fromkeys(COLUMNS, "")
            row |= {k: v.strip() for k, v in zip(header, cells, strict=False) if k in row}
            try:
                _add(result, unnamed, row, decimal_comma=mark != ",")
            except _Wrong as e:
                errors.append(f"Line {reader.line_num}: {e}")
    except csv.Error as e:
        raise InvalidDescription(f"Line {reader.line_num} cannot be read: {e}.") from e
    if errors:
        more = len(errors) - ERRORS
        end = f" And {more:,} more." if more > 0 else ""
        raise InvalidDescription(" ".join(errors[:ERRORS]) + end)
    if not (result.dids or result.dtcs or result.families):
        raise InvalidDescription("This file has no name of a DID or a DTC.")
    return result


def _text(content: bytes) -> str:
    """Excel writes UTF-8 with a mark, UTF-16, or the code page of Windows."""
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


def _header(cells: list[str]) -> list[str]:
    header = [x.strip().lower() for x in cells]
    if missing := [x for x in NEEDED if x not in header]:
        raise InvalidDescription(
            f"The first line must name the columns. Missing: {', '.join(missing)}."
            f" Possible are {', '.join(COLUMNS)}."
        )
    if twice := next((x for x in COLUMNS if header.count(x) > 1), None):
        raise InvalidDescription(f"The column {twice} is there more than once.")
    return header


def _add(
    result: Description, unnamed: set[tuple[Ecu, int]], row: dict[str, str], decimal_comma: bool
) -> None:
    kind, name = row["type"].upper(), row["name"]
    if kind not in ("DID", "DTC"):
        raise _Wrong(f"The type is “{row['type'][:20]}”, but must be DID or DTC.")
    if len(name) > MOST_NAME:
        raise _Wrong(f"The name is longer than {MOST_NAME} characters.")
    ecu = _hex(row["ecu"], 0x1FFFFFFF, "a CAN identifier") if row["ecu"] else None
    if kind == "DTC":
        if name:
            _add_dtc(result, ecu, row["id"], name)
        return
    did = _hex(row["id"], 0xFFFF, "a DID")
    before = result.dids.get((ecu, did), ())
    # Without its name, the values after it would be read from the wrong bytes.
    if (ecu, did) in unnamed or (not name and (before or _is_number(row))):
        raise _Wrong(f"A value of 0x{did:04X} has no name.")
    if not name:
        unnamed.add((ecu, did))
        return
    if before and before[-1].length is None:
        raise _Wrong(f"The line before for 0x{did:04X} needs a length, because this one follows.")
    result.dids[ecu, did] = (*before, _part(name, row, decimal_comma))


def _hex(text: str, most: int, what: str) -> int:
    found = _HEX.fullmatch(text.upper())
    if not found or int(found[1], 16) > most:
        excel = " Excel has changed it: use the cell format Text." if "E+" in text.upper() else ""
        raise _Wrong(f"“{text[:20]}” is not {what} in hexadecimal digits.{excel}")
    return int(found[1], 16)


def _add_dtc(result: Description, ecu: Ecu, text: str, name: str) -> None:
    if found := _DTC.fullmatch(text.upper()):
        letter, digits, failure = found.groups()
        number = "PCBU".index(letter) << 14 | int(digits, 16)
        place = result.dtcs if failure else result.families
        key = ecu, number << 8 | int(failure, 16) if failure else number
    else:
        place, key = result.dtcs, (ecu, _hex(text, 0xFFFFFF, "a DTC, such as P0301-00, or"))
    if place.get(key, name) != name:
        raise _Wrong(f"{text} has another name in an earlier line.")
    place[key] = name


def _is_number(row: dict[str, str]) -> bool:
    """Without any of them, the data stay as they are: as text, or as bytes."""
    return any(row[x] for x in ("factor", "offset", "unit", "signed"))


def _part(name: str, row: dict[str, str], decimal_comma: bool) -> Part:
    length = None
    if row["length"]:
        if not re.fullmatch(r"[0-9]{1,4}", row["length"]) or not 0 < int(row["length"]) <= LONGEST:
            raise _Wrong(f"The length is “{row['length'][:20]}”, but must be a number of bytes.")
        length = int(row["length"])
    if not _is_number(row):
        return Part(name, length)
    if length is None or length > LONGEST_NUMBER:
        raise _Wrong(f"A value with a unit or a factor needs a length of 1 to {LONGEST_NUMBER}.")
    if len(row["unit"]) > MOST_UNIT:
        raise _Wrong(f"The unit is longer than {MOST_UNIT} characters.")
    signed = row["signed"].lower()
    if signed not in _YES | _NO:
        raise _Wrong(f"“{row['signed'][:20]}” in the column signed must be yes or no.")
    factor, offset = (
        _decimal(row[x], usual, decimal_comma) for x, usual in (("factor", 1), ("offset", 0))
    )
    if not factor:
        raise _Wrong("The factor cannot be 0.")
    return Part(name, length, True, factor, offset, row["unit"], signed in _YES)


def _decimal(text: str, usual: int, decimal_comma: bool) -> Decimal:
    if not text:
        return Decimal(usual)
    try:
        x = Decimal(text.replace(",", ".") if decimal_comma else text)
    except InvalidOperation:
        x = Decimal("NaN")
    if not x.is_finite() or (x and abs(x.adjusted()) > 30):
        raise _Wrong(f"“{text[:20]}” is not a number.")
    return x
