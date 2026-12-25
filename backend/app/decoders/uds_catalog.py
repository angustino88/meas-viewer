"""What files of the user say about the diagnostics of ECUs: names, units, texts, and how data are
split.

A message says neither what its data mean nor how long they are. Only such a file knows it. Each
format has a reader that makes a `Description`; everything else only knows the `Catalog`.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from app.decoders.uds_values import Node, pack, unpack
from app.domain import buses


class InvalidDescription(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Identifier:
    name: str  # Empty: those of its values say enough
    parts: tuple[Node, ...] = ()  # the values in its data. Empty: only its name is known

    @property
    def title(self) -> str:
        names = [p.name for p in self.parts if p.name]
        return self.name or ", ".join(names[:3]) + (" …" if len(names) > 3 else "")


@dataclass(slots=True)
class Names:
    """What is known about one ECU."""

    dids: dict[int, Identifier] = field(default_factory=dict)
    dtcs: dict[int, str] = field(default_factory=dict)
    # Without the failure type, such as P0301. The number has no last byte.
    families: dict[int, str] = field(default_factory=dict)
    routines: dict[int, str] = field(default_factory=dict)
    # Data of a routine. The number is made of the first four bytes of the message.
    actions: dict[int, tuple[Node, ...]] = field(default_factory=dict)
    # Extended data of a DTC, after its status, for each sub-function of service 0x19
    records: dict[int, tuple[Node, ...]] = field(default_factory=dict)

    def identifier(self, did: int) -> str:
        return self.dids[did].title if did in self.dids else ""

    def dtc(self, number: int) -> str:
        return self.dtcs.get(number) or self.families.get(number >> 8, "")

    def update(self, other: Names) -> None:
        for kind in KINDS:
            getattr(self, kind).update(getattr(other, kind))


KINDS = ("dids", "dtcs", "families", "routines", "actions", "records")
UNNAMED = Names()


@dataclass(slots=True)
class Layer:
    """One ECU in a file, or one variant of it. In a CSV file: the lines for one ECU."""

    name: str
    title: str
    ids: tuple[int, ...]  # see buses.ecu_number. Empty: in a CSV file all ECUs, else not known
    names: Names
    base: str = ""  # of a variant: the name of the ECU


# The last one wins, for each DID and DTC.
FORMATS = ("cdd", "odx", "csv")
Choices = Mapping[str, str]  # number of an ECU: name of the layer, or empty for none


@dataclass(slots=True)
class Description:
    format: str
    layers: list[Layer]
    unread: int = 0  # DIDs and routines whose data are described in a way that cannot be read

    @property
    def ecus(self) -> list[int]:
        return sorted({i for layer in self.layers for i in layer.ids})

    def layers_of(self, ecu: Collection[int], choices: Choices) -> list[Layer]:
        """What is said about an ECU."""
        if self.format == "csv":
            plain = {buses.plain_number(i) for i in ecu}
            return [x for x in self.layers if not x.ids or x.ids[0] in plain]
        return [x] if (x := self.layer(ecu, choices)) else []

    def layer(self, ecu: Collection[int], choices: Choices) -> Layer | None:
        """The one that the user has chosen for this ECU. Otherwise the one with its identifiers,
        but not if there are several. The same rule is in diagnostics.ts."""
        for i in ecu:
            if str(i) in choices:
                return next((x for x in self.layers if x.name == choices[str(i)]), None)
        for variants in (False, True):
            fitting = [x for x in self.layers if bool(x.base) == variants and set(x.ids) & set(ecu)]
            if fitting:
                return fitting[0] if len(fitting) == 1 else None
        return None


class Catalog:
    def __init__(self, files: Sequence[tuple[Description, Choices]] = ()):
        """Of the same format, the last file wins."""
        self.files = files
        self._names: dict[frozenset[int], Names] = {}

    def _order(self, ecu: Collection[int]) -> list[tuple[Description, Layer]]:
        """The last one wins. In CSV files, what is said for one ECU goes before what is said for
        all of them."""
        found = [(file, x) for file, choices in self.files for x in file.layers_of(ecu, choices)]
        found.sort(
            key=lambda x: (FORMATS.index(x[0].format), x[0].format == "csv" and x[1].ids != ())
        )
        return found

    def names(self, ecu: Collection[int]) -> Names:
        """`ecu`: its numbers, that of the requests and that of the responses."""
        key = frozenset(ecu)
        if key not in self._names:
            order, result = self._order(key), Names()
            for kind in FORMATS:
                mine = Names()
                for file, layer in order:
                    if file.format == kind:
                        mine.update(layer.names)
                if mine.families:  # P0301 of a CSV file goes before P0301-11 of an ODX file
                    result.dtcs = {
                        n: x for n, x in result.dtcs.items() if n >> 8 not in mine.families
                    }
                result.update(mine)
            self._names[key] = result
        return self._names[key]

    def only(self, kind: str) -> Catalog:
        return Catalog([x for x in self.files if x[0].format == kind])

    def source(
        self, ecu: Collection[int], kind: str, number: int
    ) -> tuple[Description, Layer] | None:
        """Which file says it, after `names` has found something."""
        text = self.names(ecu).dtc(number) if kind == "dtcs" else None
        for file, layer in reversed(self._order(ecu)):
            if kind == "dtcs" and layer.names.dtc(number) == text:
                return file, layer
            if kind != "dtcs" and number in getattr(layer.names, kind):
                return file, layer
        return None


# ---------------------------------------------------------------- to keep it in a file


def to_json(x: Description) -> str:
    """Variants share most of their content, which is written only once."""
    shared: list = []
    places: dict[object, int] = {}
    known: dict[int, int] = {}  # so that not everything is compared again and again

    def place(item: object) -> int:
        if id(item) not in known:
            if item not in places:
                places[item] = len(shared)
                named = isinstance(item, Identifier)
                shared.append([item.name, pack(item.parts)] if named else pack(item))
            known[id(item)] = places[item]
        return known[id(item)]

    layers = []
    for layer in x.layers:
        n = layer.names
        layers.append(
            {
                "name": layer.name,
                "title": layer.title,
                "ids": layer.ids,
                "base": layer.base,
                "dids": {k: place(v) for k, v in n.dids.items()},
                "actions": {k: place(v) for k, v in n.actions.items()},
                "records": {k: place(v) for k, v in n.records.items()},
                **{k: getattr(n, k) for k in ("dtcs", "families", "routines")},
            }
        )
    content = {"format": x.format, "unread": x.unread, "shared": shared, "layers": layers}
    return json.dumps(content, separators=(",", ":"))


def from_json(text: str | bytes) -> Description:
    content = json.loads(text)
    shared: list = [None] * len(content["shared"])

    def take(i: int, named: bool):
        if shared[i] is None:
            x = content["shared"][i]
            shared[i] = Identifier(x[0], unpack(x[1])) if named else unpack(x)
        return shared[i]

    layers = []
    for x in content["layers"]:
        names = Names(
            {int(k): take(v, True) for k, v in x["dids"].items()},
            *({int(k): v for k, v in x[kind].items()} for kind in ("dtcs", "families", "routines")),
            *(
                {int(k): take(v, False) for k, v in x[kind].items()}
                for kind in ("actions", "records")
            ),
        )
        layers.append(Layer(x["name"], x["title"], tuple(x["ids"]), names, x["base"]))
    return Description(content["format"], layers, content["unread"])
