"""Names and units for the diagnostics from a CSV file, which a user can write in Excel."""

import codecs
import csv
import io
import re
from decimal import Decimal, InvalidOperation

from app.decoders.uds_catalog import Description, Identifier, InvalidDescription, Layer, Names
from app.decoders.uds_values import Part, Scale

COLUMNS = (
    *("type", "id", "ecu", "name", "length", "factor", "offset", "unit", "signed"),
    *("byte", "bit", "bits", "order", "texts"),  # not in older files
)
NEEDED = COLUMNS[:2] + ("name",)
MOST_BYTES = 10_000_000
MOST_LINES = 200_000
MOST_NAME = 300
MOST_UNIT = 30
LONGEST_NUMBER = 8  # bytes
LONGEST = 4095
MOST_TEXTS = 1000  # of one value
ERRORS = 5  # that are named in one answer

Ecu = int | None  # its CAN identifier or logical address, or None for all of them


class _Lines:
    """What was read so far."""

    def __init__(self) -> None:
        self.dids: dict[tuple[Ecu, int], tuple[Part, ...]] = {}
        self.dtcs: dict[tuple[Ecu, int], str] = {}
        self.families: dict[tuple[Ecu, int], str] = {}
        self.unnamed: set[tuple[Ecu, int]] = set()

    def description(self) -> Description:
        layers: dict[Ecu, Names] = {}
        for (ecu, did), parts in self.dids.items():
            layers.setdefault(ecu, Names()).dids[did] = Identifier("", parts)
        for (ecu, number), name in self.dtcs.items():
            layers.setdefault(ecu, Names()).dtcs[number] = name
        for (ecu, number), name in self.families.items():
            layers.setdefault(ecu, Names()).families[number] = name
        return Description(
            "csv", [Layer("", "", () if ecu is None else (ecu,), x) for ecu, x in layers.items()]
        )


_DTC = re.compile(r"([PCBU])([0-3][0-9A-F]{3})(?:-?([0-9A-F]{2}))?")
_HEX = re.compile(r"(?:0X)?([0-9A-F]+)")
_YES, _NO = {"yes", "y", "true", "1", "x", "signed"}, {"", "no", "n", "false", "0", "unsigned"}
_ORDERS = {"": False, "motorola": False, "big": False, "intel": True, "little": True}


class _Wrong(Exception):
    pass


def read_csv(content: bytes) -> Description:
    """A line for each value of an identifier, and for each DTC. The columns can be in any order.

    Several lines with the same DID are the values in it, one after the other, or where `byte` and
    `bit` say. Lines without a name are left out, so that not everything in a file from
    `starting_file` must be filled in.
    """
    if len(content) > MOST_BYTES:
        raise InvalidDescription("This file is too large. 10 MB are possible.")
    text = _text(content)
    lines = text.splitlines(keepends=True)
    first = next((line for line in lines if line.strip() and not _is_comment(line)), "")
    mark = max(";,\t", key=first.count)
    result = _Lines()
    errors: list[str] = []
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
                _add(result, row, decimal_comma=mark != ",")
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
    return result.description()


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


def _add(result: _Lines, row: dict[str, str], decimal_comma: bool) -> None:
    kind, name = row["type"].upper(), row["name"]
    if kind not in ("DID", "DTC"):
        raise _Wrong(f"The type is “{row['type'][:20]}”, but must be DID or DTC.")
    if len(name) > MOST_NAME:
        raise _Wrong(f"The name is longer than {MOST_NAME} characters.")
    what = "a CAN identifier or a logical address"
    ecu = _hex(row["ecu"], 0x1FFFFFFF, what) if row["ecu"] else None
    if kind == "DTC":
        if name:
            _add_dtc(result, ecu, row["id"], name)
        return
    did = _hex(row["id"], 0xFFFF, "a DID")
    before = result.dids.get((ecu, did), ())
    # Without its name, the values after it would be read from the wrong bytes.
    if (ecu, did) in result.unnamed or (not name and (before or _is_number(row))):
        raise _Wrong(f"A value of 0x{did:04X} has no name.")
    if not name:
        result.unnamed.add((ecu, did))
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


def _add_dtc(result: _Lines, ecu: Ecu, text: str, name: str) -> None:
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
    return any(
        row[x] for x in ("factor", "offset", "unit", "signed", "bit", "bits", "order", "texts")
    )


def _part(name: str, row: dict[str, str], decimal_comma: bool) -> Part:
    length = _whole(row, "length", 1, LONGEST, "a number of bytes")
    at = _whole(row, "byte", 0, LONGEST - 1, "the first byte of the value, counted from 0")
    if (at or 0) + (length or 0) > LONGEST:
        raise _Wrong(f"The value ends after byte {LONGEST - 1}, the last one that is possible.")
    if not _is_number(row):
        return Part(name, length, at=at)
    bit, bits, length = _bits(row, length)
    if length is None or length > LONGEST_NUMBER:
        raise _Wrong(
            "A value with a unit, a factor, bits, an order or texts"
            f" needs a length of 1 to {LONGEST_NUMBER}."
        )
    if len(row["unit"]) > MOST_UNIT:
        raise _Wrong(f"The unit is longer than {MOST_UNIT} characters.")
    signed = row["signed"].lower()
    if signed not in _YES | _NO:
        raise _Wrong(f"“{row['signed'][:20]}” in the column signed must be yes or no.")
    if (order := row["order"].lower()) not in _ORDERS:
        raise _Wrong(f"The order is “{row['order'][:20]}”, but must be intel or motorola.")
    factor, offset = (
        _decimal(row[x], usual, decimal_comma) for x, usual in (("factor", 1), ("offset", 0))
    )
    if not factor:
        raise _Wrong("The factor cannot be 0.")
    scales = _texts(row["texts"], bits or 8 * length, signed in _YES)
    if scales and any(row[x] for x in ("factor", "offset", "unit")):
        scales += (Scale(up=(offset, factor)),)  # all numbers without a text
    return Part(
        *(name, length, True, factor, offset, row["unit"], signed in _YES),
        at=at,
        bit=bit,
        bits=bits,
        little=_ORDERS[order],
        scales=scales,
    )


def _whole(row: dict[str, str], column: str, least: int, most: int, what: str) -> int | None:
    if not (text := row[column]):
        return None
    if not re.fullmatch(r"[0-9]{1,4}", text) or not least <= int(text) <= most:
        raise _Wrong(f"The {column} is “{text[:20]}”, but must be {what}.")
    return int(text)


def _bits(row: dict[str, str], length: int | None) -> tuple[int, int, int | None]:
    """The lowest bit, how many bits, and the bytes with them. No bits: all of the bytes."""
    most = 8 * LONGEST_NUMBER
    bit = _whole(row, "bit", 0, most - 1, "the lowest bit of the value, counted from 0")
    bits = _whole(row, "bits", 1, most, f"how many bits the value has, 1 to {most}")
    if bit is None and bits is None:
        return 0, 0, length
    if not row["byte"]:  # the next one, or the same one as the line before?
        raise _Wrong("A value with bits needs its first byte in the column byte.")
    bit, bits = bit or 0, bits or 1
    if length is None:
        length = (bit + bits + 7) // 8
    elif bit + bits > 8 * length:
        has = f"{length} byte{'' if length == 1 else 's'}"
        raise _Wrong(f"Bit {bit + bits - 1} is not in a value with {has}. Bits count from 0.")
    return bit, bits, length


def _texts(text: str, bits: int, signed: bool) -> tuple[Scale, ...]:
    """0=Off|1=On"""
    found: dict[int, Scale] = {}
    low, high = (-1 << bits - 1, (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)
    for one in filter(None, (x.strip() for x in text.split("|"))):
        number, mark, words = (x.strip() for x in one.partition("="))
        if not mark or not words or not re.fullmatch(r"-?[0-9]{1,20}|0[xX][0-9a-fA-F]+", number):
            raise _Wrong(f"“{one[:30]}” in the column texts must be as in 0=Off|1=On.")
        x = int(number, 16 if number[:2] in ("0x", "0X") else 10)
        if not low <= x <= high:
            raise _Wrong(f"The value never is {number[:20]}, which has a text. It has {bits} bits.")
        if x in found:
            raise _Wrong(f"{number} has two texts.")
        if len(words) > MOST_NAME:
            raise _Wrong(f"A text is longer than {MOST_NAME} characters.")
        found[x] = Scale(Decimal(x), Decimal(x), words)
    if len(found) > MOST_TEXTS:
        raise _Wrong(f"A value can have {MOST_TEXTS:,} texts.")
    return tuple(found.values())


def cells(p: Part) -> dict[str, str]:
    """The line of a value as `read_csv` reads it, without its DID."""
    row = {"name": p.name, "length": str(p.length or ""), "byte": "" if p.at is None else str(p.at)}
    if not p.number:
        return row
    row["signed"] = "yes" if p.signed else "no"
    if not p.is_state:
        row |= {"factor": f"{p.factor:f}", "offset": f"{p.offset:f}", "unit": p.unit}
    if p.bits:
        row |= {"bit": str(p.bit), "bits": str(p.bits)}
    if p.little:
        row["order"] = "intel"
    row["texts"] = "|".join(f"{x.low}={x.text}" for x in p.scales if x.text)
    return row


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
