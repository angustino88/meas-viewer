"""ARXML files: the frames and PDUs of CAN, LIN, FlexRay and Ethernet clusters.

cantools reads only CAN clusters. What a PDU contains is described in the same way for all buses,
so its loader is used for that, and this one finds the PDUs of the other buses.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from xml.etree import ElementTree

from cantools.database.can import Message
from cantools.database.can.formats import arxml
from cantools.database.can.formats.arxml.message_specifics import AutosarMessageSpecifics
from cantools.database.can.formats.arxml.system_loader import SystemLoader
from cantools.database.can.formats.arxml.utils import parse_number_string

from app.domain import buses

log = logging.getLogger(__name__)

MOST_BITS = 64  # of a signal. Longer ones are arrays of bytes and no numbers
CYCLES = 64  # of FlexRay, then it counts from 0 again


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
            cluster.messages.append(self._load_message(name, triggering))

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
        own = {id(x) for x in self._all(element, "PDU-TRIGGERING")}
        known = set()

        def read(entry: ElementTree.Element) -> None:
            header = self._number(entry, "HEADER-ID")
            triggering = self._get_unique_arxml_child(entry, "&PDU-TRIGGERING")
            if triggering is None or id(triggering) not in own or header in (*known, None):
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
        for pdu, first in pdus:
            selector, size, found, cycle, inner, _ = self._load_pdu(pdu, name, selector)
            for signal in found:
                signal.start += 8 * first
            signals += found
            cycles += [cycle] if cycle else []
            end = max(end, first + (size or 0))
            paths += [self._node_to_arxml_path[pdu], *inner]
        _make_unique(signals)
        specifics = AutosarMessageSpecifics()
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
        return message


def _make_unique(signals: list) -> None:
    """Two PDUs of one frame can have signals with the same name."""
    known: dict[str, int] = {}
    for signal in signals:
        count = known[signal.name] = known.get(signal.name, 0) + 1
        if count > 1:
            signal.name = f"{signal.name}_{count}"
