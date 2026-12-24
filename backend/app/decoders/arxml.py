"""ARXML files: the frames and PDUs of CAN, LIN, FlexRay and Ethernet clusters.

cantools reads only CAN clusters. What a PDU contains is described in the same way for all buses,
so its loader is used for that, and this one finds the PDUs of the other buses.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from xml.etree import ElementTree

from cantools.database.can import Message
from cantools.database.can.formats import arxml
from cantools.database.can.formats.arxml.message_specifics import AutosarMessageSpecifics
from cantools.database.can.formats.arxml.system_loader import SystemLoader
from cantools.database.can.formats.arxml.utils import parse_number_string

from app.decoders import containers, e2e
from app.decoders.bulk import signal_bits
from app.decoders.containers import Container, Pdu
from app.domain import buses

log = logging.getLogger(__name__)

MOST_BITS = 64  # of a signal. Longer ones are arrays of bytes and no numbers
CYCLES = 64  # of FlexRay, then it counts from 0 again
HEADERS = {"NO-HEADER": 0, "SHORT-HEADER": containers.SHORT, "LONG-HEADER": containers.LONG}
# Bytes in front of the content of a secured PDU
SECURED_HEADERS = {
    "SECURED-PDU-HEADER-08-BIT": 1,
    "SECURED-PDU-HEADER-16-BIT": 2,
    "SECURED-PDU-HEADER-32-BIT": 4,
}


@dataclass
class Cluster:
    """The messages of one bus."""

    name: str
    bus: int
    messages: list[Message]
    # FlexRay only: slot, A or B, first cycle and repetition of each message
    slots: list[tuple[int, int, int, int]] = field(default_factory=list)
    unread: int = 0  # frames that have an error in the file, or something that is not supported


def load(text: str) -> list[Cluster]:
    root = ElementTree.fromstring(text)
    if arxml.is_ecu_extract(root):
        db = arxml.load_string(text, strict=False)
        return [Cluster("CAN", buses.CAN, _numbers(db.messages))] if db.messages else []
    return _Loader(root).clusters()


def _numbers(messages: list[Message]) -> list[Message]:
    """Without the signals that are no numbers."""
    for m in messages:
        if any(x.length is None or x.length > MOST_BITS for x in m.signals):
            m.signals[:] = [x for x in m.signals if x.length and x.length <= MOST_BITS]
            m.refresh(strict=False)
    return messages


class _Loader(SystemLoader):
    def __init__(self, root: ElementTree.Element):
        super().__init__(root, strict=False)
        self.problem: Exception | None = None  # with the first frame that cannot be read
        order = next(self._all(root, "CONTAINER-I-PDU-HEADER-BYTE-ORDER"), None)
        self._little_endian = order is not None and "LAST" in (order.text or "")
        self._accepting = [
            c
            for c in self._all(root, "CONTAINER-I-PDU")
            if self._text(c, "RX-ACCEPT-CONTAINED-I-PDU") == "ACCEPT-ALL"
        ]
        # In the PDU that is being read
        self._found: list[Container] = []
        self._protected: list[e2e.Found] = []
        self._wrapped = self._protections()
        self._start_cluster(root)

    def _start_cluster(self, element: ElementTree.Element) -> None:
        self._own = {id(x) for x in self._all(element, "PDU-TRIGGERING")}
        # What was read already, by element. A PDU has only one name in all containers of the bus.
        self._containers: dict[int, Container] = {}
        self._paths: dict[int, list[str]] = {}  # who sends one of these PDUs sends the container
        self._shared: dict[int, list[Pdu]] = {}  # by the size of the header
        self._contained: dict[int, Message | None] = {}
        self._names: set[str] = set()

    def clusters(self) -> list[Cluster]:
        readers = {
            "CAN-CLUSTER": self._can,
            "LIN-CLUSTER": self._lin,
            "FLEXRAY-CLUSTER": self._flexray,
            "ETHERNET-CLUSTER": self._ethernet,
        }
        found = []
        for tag, read in readers.items():
            for element in self._all(self._root, tag):
                name = self._get_unique_arxml_child(element, "SHORT-NAME").text
                self._start_cluster(element)
                if (cluster := read(name, element)).messages:
                    # A name is unique in its package only, and an attachment refers to it.
                    n = sum(c.name == name or c.name.startswith(f"{name} (") for c in found)
                    if n:
                        cluster.name = f"{name} ({n + 1})"
                    found.append(cluster)
        if not found and self.problem:
            raise self.problem
        self._add_senders(found)
        for cluster in found:
            _numbers(cluster.messages)
        return found

    def _add_senders(self, found: list[Cluster]) -> None:
        packages = "AR-PACKAGES" if self.autosar_version_newer(4) else "TOP-LEVEL-PACKAGES"
        messages = [m for c in found for m in c.messages]
        messages += dict.fromkeys(p.message for m in messages for p in containers.pdus_of(m))
        try:
            top = self._get_unique_arxml_child(self._root, packages)
            self._load_senders_and_receivers(top, messages)
        except Exception as exc:  # only their names are missing then
            log.info("No senders in an ARXML file: %s", exc)

    def _all(self, element: ElementTree.Element, tag: str) -> Iterator[ElementTree.Element]:
        """On every level below. The levels between differ between the versions of AUTOSAR."""
        return element.iter(f"{{{self.xml_namespace}}}{tag}")

    def _number(self, element: ElementTree.Element, tag: str) -> int | None:
        child = self._get_unique_arxml_child(element, tag)
        return None if child is None or not child.text else parse_number_string(child.text)

    def _text(self, element: ElementTree.Element, tag: str) -> str:
        child = self._get_unique_arxml_child(element, tag)
        return "" if child is None else (child.text or "").strip()

    def _each(self, cluster: Cluster, elements, read) -> None:
        """A large file nearly always has a frame that cannot be read. The others can be used."""
        for element in elements:
            try:
                read(element)
            except Exception as exc:
                log.info("Skipped a frame of %s: %s: %s", cluster.name, type(exc).__name__, exc)
                cluster.unread += 1
                self.problem = self.problem or exc

    # The buses

    def _can(self, name: str, element: ElementTree.Element) -> Cluster:
        cluster = Cluster(name, buses.CAN, [])

        def read(triggering: ElementTree.Element) -> None:
            self._found, self._protected = [], []
            message = self._load_message(name, triggering)
            message.containers = self._found
            message.protections = _settled(self._protected, message)
            cluster.messages.append(message)

        self._each(cluster, self._all(element, "CAN-FRAME-TRIGGERING"), read)
        return cluster

    def _lin(self, name: str, element: ElementTree.Element) -> Cluster:
        cluster = Cluster(name, buses.LIN, [])

        def read(triggering: ElementTree.Element) -> None:
            frame = self._get_unique_arxml_child(triggering, "&FRAME")
            identifier = self._number(triggering, "IDENTIFIER")
            # Sporadic and event triggered frames only say which of the others can be sent.
            if frame is not None and identifier is not None and self._mappings(frame):
                cluster.messages.append(self._frame(name, frame, identifier))

        self._each(cluster, self._all(element, "LIN-FRAME-TRIGGERING"), read)
        return cluster

    def _flexray(self, name: str, element: ElementTree.Element) -> Cluster:
        cluster = Cluster(name, buses.FLEXRAY, [])
        known: dict[tuple, int] = {}
        for channel in self._all(element, "FLEXRAY-PHYSICAL-CHANNEL"):
            side = self._get_unique_arxml_child(channel, "CHANNEL-NAME")
            sides = {"CHANNEL-A": buses.A, "CHANNEL-B": buses.B}.get(
                "" if side is None else (side.text or "").strip(), buses.A | buses.B
            )

            def read(triggering: ElementTree.Element, sides: int = sides) -> None:
                frame = self._get_unique_arxml_child(triggering, "&FRAME")
                timings = list(self._all(triggering, "FLEXRAY-ABSOLUTELY-SCHEDULED-TIMING"))
                if frame is None or not timings:
                    return
                for timing in timings:
                    self._add_slot(cluster, known, frame, sides, timing)

            self._each(cluster, self._all(channel, "FLEXRAY-FRAME-TRIGGERING"), read)
        return cluster

    def _add_slot(self, cluster: Cluster, known: dict, frame, sides: int, timing) -> None:
        slot = self._number(timing, "SLOT-ID")
        # In both cases, the element around the value has the same name.
        *_, counter = None, *self._all(timing, "CYCLE-COUNTER")
        if counter is not None:  # in one cycle only
            first, repetition = parse_number_string(counter.text), CYCLES
        else:
            first = parse_number_string(next(self._all(timing, "BASE-CYCLE")).text)
            *_, text = self._all(timing, "CYCLE-REPETITION")
            repetition = parse_number_string(text.text.strip().rpartition("-")[2])
        # Both channels usually carry the same frame.
        key = slot, first, repetition, self._name(frame)
        if key in known:
            i = known[key]
            sides |= cluster.slots[i][1]
            cluster.slots[i] = slot, sides, first, repetition
            cluster.messages[i].frame_id = buses.flexray_id(slot, sides, first)
            return
        message = self._frame(cluster.name, frame, buses.flexray_id(slot, sides, first))
        known[key] = len(cluster.messages)
        cluster.messages.append(message)
        cluster.slots.append((slot, sides, first, repetition))

    def _ethernet(self, name: str, element: ElementTree.Element) -> Cluster:
        """The PDUs that have a header ID. It stands next to the reference to the PDU, in the
        connections of the cluster or, in newer files, in a list of its own."""
        cluster = Cluster(name, buses.PDU, [])
        known = set()

        def read(entry: ElementTree.Element) -> None:
            header = self._number(entry, "HEADER-ID")
            triggering = self._get_unique_arxml_child(entry, "&PDU-TRIGGERING")
            if triggering is None or id(triggering) not in self._own or header in (*known, None):
                return
            pdu = self._get_unique_arxml_child(triggering, "&I-PDU")
            cluster.messages.append(self._message(name, self._name(pdu), header, [(pdu, 0)]))
            known.add(header)

        for tag in ("SOCKET-CONNECTION-IPDU-IDENTIFIER", "SO-CON-I-PDU-IDENTIFIER"):
            self._each(cluster, self._all(self._root, tag), read)
        return cluster

    # What is in a frame

    def _name(self, element: ElementTree.Element) -> str:
        return self._get_unique_arxml_child(element, "SHORT-NAME").text

    def _mappings(self, frame: ElementTree.Element) -> list[ElementTree.Element]:
        return self._get_arxml_children(frame, ["PDU-TO-FRAME-MAPPINGS", "*PDU-TO-FRAME-MAPPING"])

    def _frame(self, cluster: str, frame: ElementTree.Element, identifier: int) -> Message:
        pdus = []
        for mapping in self._mappings(frame):
            if (pdu := self._get_unique_arxml_child(mapping, "&PDU")) is not None:
                pdus.append((pdu, (self._number(mapping, "START-POSITION") or 0) // 8))
        length = self._number(frame, "FRAME-LENGTH")
        return self._message(cluster, self._name(frame), identifier, pdus, length)

    def _message(
        self,
        cluster: str,
        name: str,
        identifier: int,
        pdus: list[tuple[ElementTree.Element, int]],
        length: int | None = None,
    ) -> Message:
        """`pdus` with the byte where each begins."""
        signals, cycles, selector, end, paths = [], [], 1, 0, []
        inside: list[Container] = []
        protected: list[e2e.Found] = []
        specifics = AutosarMessageSpecifics()
        for pdu, first in pdus:
            self._found, self._protected = [], []
            selector, size, found, cycle, inner, _ = self._load_pdu(pdu, name, selector)
            if self._kind(pdu) == "SECURED-I-PDU":
                self._load_secured_properties(self._name(pdu), pdu, found, specifics)
            for signal in found:
                signal.start += 8 * first
            last = first + size if size and len(pdus) > 1 else None  # otherwise to the end
            inside += [replace(c, start=c.start + first, end=last) for c in self._found]
            protected += [x.moved(first) for x in self._protected]
            signals += found
            cycles += [cycle] if cycle else []
            end = max(end, first + (size or 0))
            paths += [self._node_to_arxml_path[pdu], *inner]
        _make_unique(signals)
        specifics._pdu_paths = paths
        message = Message(
            frame_id=0,  # cantools allows only identifiers of CAN here
            name=name,
            length=length or end,
            signals=signals,
            comment=self._load_comments(pdus[0][0]) if len(pdus) == 1 else None,
            cycle_time=min(cycles, default=None),
            bus_name=cluster,
            autosar_specifics=specifics,
            strict=False,
        )
        message.frame_id = identifier
        message.containers = inside
        message.protections = _settled(protected, message)
        return message

    # Containers

    def _load_pdu(self, pdu: ElementTree.Element, frame_name: str, next_selector_idx: int):
        """cantools knows only containers with short headers and a list of their PDUs."""
        kind = self._kind(pdu)
        if kind == "CONTAINER-I-PDU":
            found, protected = self._found, self._protected
            container = self._container(pdu)
            self._found, self._protected = [*found, container], protected
            size = self._number(pdu, "LENGTH")
            return next_selector_idx, size, [], None, self._paths[id(pdu)], None
        if kind != "SECURED-I-PDU":
            result = super()._load_pdu(pdu, frame_name, next_selector_idx)
            if kind == "I-SIGNAL-I-PDU":
                self._protect(pdu, result[2])
            return result
        before, protected = len(self._found), len(self._protected)
        selector, _, signals, cycle, paths, _ = super()._load_pdu(
            pdu, frame_name, next_selector_idx
        )
        size = self._number(pdu, "LENGTH")  # with freshness and authenticator
        if self._text(pdu, "USE-AS-CRYPTOGRAPHIC-I-PDU") in ("true", "1"):
            # It only proves the content of another message.
            del self._found[before:], self._protected[protected:]
            return selector, size, [], None, [], None
        first = self._secured_header(pdu)
        for signal in signals:
            signal.start += 8 * first
        self._found[before:] = [replace(c, start=c.start + first) for c in self._found[before:]]
        self._protected[protected:] = [x.moved(first) for x in self._protected[protected:]]
        return selector, size, signals, cycle, paths, None

    def _kind(self, element: ElementTree.Element) -> str:
        return element.tag.rpartition("}")[2]

    def _secured_header(self, pdu: ElementTree.Element) -> int:
        return SECURED_HEADERS.get(self._text(pdu, "USE-SECURED-PDU-HEADER"), 0)

    def _load_secured_properties(self, message_name, pdu, signals, autosar_specifics) -> None:
        """Freshness and authenticator, which cantools puts behind the longest content."""
        before = len(signals)
        try:
            super()._load_secured_properties(message_name, pdu, signals, autosar_specifics)
        except TypeError as exc:  # an authenticator without freshness. The content can be read
            log.info("Skipped the authenticator of %s: %s", message_name, exc)
        payload = self._get_unique_arxml_child(pdu, ["&PAYLOAD", "&I-PDU"])
        alone = self._text(pdu, "USE-AS-CRYPTOGRAPHIC-I-PDU") in ("true", "1")
        if alone or self._kind(payload) == "CONTAINER-I-PDU":
            del signals[before:]  # they are somewhere else
        for signal in signals[before:]:
            signal.start += 8 * self._secured_header(pdu)

    def _container(self, element: ElementTree.Element) -> Container:
        if id(element) not in self._containers:
            header = HEADERS[self._text(element, "HEADER-TYPE")]
            own = self._read_pdus(self._entries(element), header)
            self._paths[id(element)] = [x for p in own for x in p.message.autosar.pdu_paths]
            if header:
                accepts = any(element is c for c in self._accepting)
                known: dict[int | None, Pdu] = {}
                for pdu in [*own, *(self._shared_pdus(header) if accepts else [])]:
                    known.setdefault(pdu.header, pdu)
                own = list(known.values())
            self._containers[id(element)] = Container(header, self._little_endian, own)
        return self._containers[id(element)]

    def _shared_pdus(self, header: int) -> list[Pdu]:
        """Any container that accepts all PDUs can have those of the others of this kind too."""
        if header not in self._shared:
            entries = [e for c in self._accepting for e in self._entries(c)]
            # Two buses can have the same ID. That of the own bus is the better guess.
            entries.sort(key=lambda e: id(e[0]) not in self._own)
            self._shared[header] = self._read_pdus(entries, header)
        return self._shared[header]

    def _read_pdus(self, entries: list[tuple], header: int) -> list[Pdu]:
        result = []
        for triggering, props in entries:
            try:
                result.append(self._pdu(triggering, props, header))
            except Exception as exc:  # it is unknown then, and the others can be read
                log.info("Skipped a PDU of a container: %s: %s", type(exc).__name__, exc)
        return result

    def _entries(self, container: ElementTree.Element) -> list[tuple]:
        """The references to its PDUs, and their properties if the container has them."""
        result = []
        wanted = f"{{{self.xml_namespace}}}CONTAINED-PDU-TRIGGERING-REF"
        for tag in ("CONTAINED-PDU-TRIGGERING-REFS", "CONTAINED-I-PDU-TRIGGERING-PROPSS"):
            if (group := self._get_unique_arxml_child(container, tag)) is None:
                continue
            # Either the references themselves, or one in each of the properties
            for owner in [group, *group]:
                for reference in owner.findall(wanted):
                    triggering = self._follow_arxml_reference(
                        base_elem=owner,
                        arxml_path=reference.text,
                        dest_tag_name=reference.attrib.get("DEST"),
                        refbase_name=reference.attrib.get("BASE"),
                    )
                    if triggering is not None:
                        result.append((triggering, None if owner is group else owner))
        return result

    def _pdu(self, triggering: ElementTree.Element, props, header: int) -> Pdu:
        element = self._get_unique_arxml_child(triggering, "&I-PDU")
        if props is None:
            props = self._get_unique_arxml_child(element, "CONTAINED-I-PDU-PROPS")
        message = self._contained_message(element)
        if header:
            size = "SHORT" if header == containers.SHORT else "LONG"
            if (number := self._number(props, f"HEADER-ID-{size}-HEADER")) is None:
                raise ValueError(f"{message.name} has no ID")
            return Pdu(message, number)
        if (offset := self._number(props, "OFFSET")) is None:
            raise ValueError(f"{message.name} has no place")
        return Pdu(
            message,
            offset=offset,
            update_bit=self._number(props, "UPDATE-INDICATION-BIT-POSITION"),
            any_length=self._text(element, "HAS-DYNAMIC-LENGTH") in ("true", "1"),
        )

    def _contained_message(self, element: ElementTree.Element) -> Message:
        if id(element) not in self._contained:
            self._contained[id(element)] = None  # also when it cannot be read
            name = first = self._name(element)
            message = self._message("", name, 0, [(element, 0)])
            if containers.of(message):
                raise ValueError(f"{name} is a container in a container")
            n = 1
            while name in self._names:
                n += 1
                name = f"{first} ({n})"
            self._names.add(name)
            message.name = name
            self._contained[id(element)] = _numbers([message])[0]
        if (message := self._contained[id(element)]) is None:
            raise ValueError(f"{self._name(element)} cannot be read")
        return message

    # End-to-end protection

    def _protections(self) -> dict[int, list[tuple]]:
        """Those that refer to a PDU, by its element: profile, group and first bit."""
        result: dict[int, list[tuple]] = {}
        for entry in self._all(self._root, "END-TO-END-PROTECTION"):
            for place in self._all(entry, "END-TO-END-PROTECTION-I-SIGNAL-I-PDU"):
                try:
                    profile = self._get_unique_arxml_child(entry, "END-TO-END-PROFILE")
                    pdu = self._get_unique_arxml_child(place, "&I-SIGNAL-I-PDU")
                    group = self._get_unique_arxml_child(place, "&I-SIGNAL-GROUP")
                    offset = self._number(place, "DATA-OFFSET") or 0
                    if profile is not None and pdu is not None:
                        result.setdefault(id(pdu), []).append((profile, group, offset))
                except Exception as exc:
                    log.info("Skipped a protection: %s: %s", type(exc).__name__, exc)
        return result

    def _protect(self, pdu: ElementTree.Element, signals: list) -> None:
        """Finds how the signals of a PDU are protected. They can also be read without this."""
        try:
            found = [*self._transformed(pdu, signals), *self._wrapped_in(pdu, signals)]
        except Exception as exc:
            log.info("Skipped the protection of a PDU: %s: %s", type(exc).__name__, exc)
            return
        known = {x.crc_at for x in self._protected}
        for x in found:
            if x.crc_at not in known:  # otherwise the file says it twice
                known.add(x.crc_at)
                self._protected.append(x)

    def _wrapped_in(self, pdu: ElementTree.Element, signals: list) -> Iterator[e2e.Found]:
        for settings, group, first in self._wrapped.get(id(pdu), []):
            profile = e2e.profile_of(self._text(settings, "CATEGORY"))
            if not profile:
                continue
            name = self._name(pdu if group is None else group)
            length = self._number(settings, "DATA-LENGTH")
            yield self._found_protection(
                pdu, name, signals, profile, settings, settings, first // 8, length, length, 0
            )

    def _transformed(self, pdu: ElementTree.Element, signals: list) -> Iterator[e2e.Found]:
        mappings = self._get_arxml_children(
            pdu, ["I-SIGNAL-TO-PDU-MAPPINGS", "*I-SIGNAL-TO-I-PDU-MAPPING"]
        )
        for mapping in mappings:
            owner = self._get_unique_arxml_child(mapping, "&I-SIGNAL-GROUP")
            members = "I-SIGNAL-REFS", "*&I-SIGNAL"
            if owner is None:
                owner, members = self._get_unique_arxml_child(mapping, "&I-SIGNAL"), ()
            if owner is None:
                continue
            tag = "END-TO-END-TRANSFORMATION-I-SIGNAL-PROPS"
            for props in self._get_arxml_children(
                owner,
                [
                    "TRANSFORMATION-I-SIGNAL-PROPSS",
                    f"*{tag}",
                    f"{tag}-VARIANTS",
                    f"*{tag}-CONDITIONAL",
                ],
            ):
                about = self._get_unique_arxml_child(
                    props,
                    [
                        "&TRANSFORMER",
                        "TRANSFORMATION-DESCRIPTIONS",
                        "END-TO-END-TRANSFORMATION-DESCRIPTION",
                    ],
                )
                profile = about is not None and e2e.profile_of(self._text(about, "PROFILE-NAME"))
                if not profile:
                    continue
                inside = self._get_arxml_children(owner, list(members)) if members else [owner]
                names = {self._load_signal_name(x) for x in inside}
                bits = [
                    bit for x in signals if x.name in names and x.length for bit in signal_bits(x)
                ]
                same = self._number(props, "DATA-LENGTH")
                least = same or self._number(props, "MIN-DATA-LENGTH")
                most = same or self._number(props, "MAX-DATA-LENGTH")
                first = min(bits, default=0) // 8
                size = self._number(pdu, "LENGTH")
                if most and size:  # the group can begin with bytes that are not used
                    first = max(0, min(first, size - most // 8))
                yield self._found_protection(
                    pdu,
                    self._name(owner),
                    signals,
                    profile,
                    about,
                    props,
                    first,
                    least,
                    most,
                    self._number(about, "OFFSET") or 0,
                )

    def _found_protection(
        self, pdu, name, signals, profile, settings, props, first, least, most, offset
    ) -> e2e.Found:
        """All places in the settings are bits from the first protected byte on."""
        values = self._get_arxml_children(props, ["DATA-IDS", "*DATA-ID"])
        ids = tuple(parse_number_string(x.text) for x in values)
        if profile.ids:
            ids = ids[: profile.ids]
        crc_at, counter_at = offset + profile.crc_at, offset + profile.counter_at
        if profile.crc_bits == 8:  # only these can have places of their own
            crc_at = _or(self._number(settings, "CRC-OFFSET"), crc_at)
            counter_at = _or(self._number(settings, "COUNTER-OFFSET"), counter_at)
        size = self._number(pdu, "LENGTH") or 0
        end = first + most // 8 if most else size
        mode = self._text(settings, "DATA-ID-MODE") or "0"
        return e2e.Found(
            profile,
            e2e.algorithm_of(profile, mode, ids),
            name,
            ids if profile.ids else (),
            8 * first + crc_at,
            8 * first + counter_at,
            first,
            max(min(end, size or end), first + 1) - 1,
            least != most or self._text(pdu, "HAS-DYNAMIC-LENGTH") in ("true", "1"),
            signals,
        )


def _or(number: int | None, usual: int) -> int:
    return usual if number is None else number


def _settled(found: list[e2e.Found], message: Message) -> list[e2e.Protection]:
    return [p for x in found if (p := x.settled(message))]


def _make_unique(signals: list) -> None:
    """Two PDUs of one frame can have signals with the same name."""
    known: dict[str, int] = {}
    for signal in signals:
        count = known[signal.name] = known.get(signal.name, 0) + 1
        if count > 1:
            signal.name = f"{signal.name}_{count}"
