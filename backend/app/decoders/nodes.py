"""Who sends and receives the messages of two files, also when a node has another name in one."""

from collections import Counter
from itertools import groupby, product

from cantools.database.can import Message

from app.processing.names import similarity

ROLES = ("senders", "receivers")

ALIKE = 0.5  # so much of what two nodes send and receive has to be the same
SURE = 0.8
ENOUGH = 3  # so many things in common are no coincidence, whatever the names are


class Nodes:
    """A node with another name in the new file has only that name here."""

    def __init__(
        self, before: list[Message], after: list[Message], pairs: list[tuple[Message, Message]]
    ):
        old, new = _all(before), _all(after)
        self._renamed = _renamed(pairs, old - new, new - old)
        self._counts: dict[str, Counter[str]] = {x: Counter() for x in ("messages", *ROLES)}

    def names(self, found) -> list[str]:
        return sorted({self._renamed[x][0] if x in self._renamed else x for x in found})

    def of(self, *messages: Message) -> dict[str, list[str]]:
        """Of the same message in one or both files. It is counted too."""
        found = {
            "senders": self.names(x for m in messages for x in m.senders),
            "receivers": self.names(x for m in messages for s in m.signals for x in s.receivers),
        }
        for role in ROLES:
            self._counts[role].update(found[role])
        self._counts["messages"].update({*found["senders"], *found["receivers"]})
        return found

    def table(self) -> list[dict]:
        before = {new: (old, sure) for old, (new, sure) in self._renamed.items()}
        rows = []
        for name in sorted(self._counts["messages"], key=str.casefold):
            old, sure = before.get(name, (None, True))
            counts = {x: n[name] for x, n in self._counts.items()}
            rows.append({"name": name, "before": old, "sure": sure, **counts})
        return rows


def _all(messages: list[Message]) -> set[str]:
    return {x for m in messages for names in (m.senders, *_receivers(m).values()) for x in names}


def _receivers(m: Message) -> dict[str, list[str]]:
    return {s.name: s.receivers for s in m.signals}


def _renamed(
    pairs: list[tuple[Message, Message]], gone: set[str], new: set[str]
) -> dict[str, tuple[str, bool]]:
    """The new name of nodes that are gone, and if it is sure.

    A name says little: GPS can be GNSS now. But it still sends the same messages, and receives the
    same signals.
    """
    if not gone or not new:
        return {}
    # Most signals of a message have the same receivers, so there are only few different places.
    places: Counter[tuple[frozenset[str], frozenset[str]]] = Counter()
    for a, b in pairs:
        places[frozenset(gone.intersection(a.senders)), frozenset(new.intersection(b.senders))] += 1
        now = _receivers(b)
        for name, nodes in _receivers(a).items():
            if name in now:
                places[
                    frozenset(gone.intersection(nodes)), frozenset(new.intersection(now[name]))
                ] += 1
    total: Counter[str] = Counter()  # no name is both gone and new
    common: Counter[tuple[str, str]] = Counter()
    for (left, right), n in places.items():
        for x in (*left, *right):
            total[x] += n
        for both in product(left, right):
            common[both] += n

    candidates = []
    for (a, b), n in common.items():
        share, alike = n / (total[a] + total[b] - n), similarity(a, b)
        if share >= ALIKE and (n >= ENOUGH or alike >= ALIKE):
            candidates.append((share, alike, a, b))
    candidates.sort(reverse=True)

    found, used = {}, set()
    for (share, alike), group in groupby(candidates, key=lambda c: c[:2]):
        free = [(a, b) for *_, a, b in group if a not in used and b not in used]
        often = Counter(x for both in free for x in both)
        for a, b in free:
            # Two nodes that receive the same cannot be told apart. No answer is better then.
            if often[a] == often[b] == 1:
                found[a] = b, share >= SURE or alike == 1
        used.update(often)
    return found
