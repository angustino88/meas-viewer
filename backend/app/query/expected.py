"""What the DBC files say about the messages of a bus, to compare it with the recording."""

from cantools.database.can import Message

from app.decoders.dbc import Match, MessageMatcher

# The usual attribute for a message that is sent faster while something is active
FAST_CYCLE = "GenMsgCycleTimeFast"
# Names of the send type that promise a fixed cycle. Others can pause, or come only with an event.
FIXED = {"", "cyclic", "cyclicx", "periodic", "fixedperiodic", "nomsgsendtype"}
MOST_CLASSIC = 8  # bytes in a frame that is not CAN FD


def of(match: Match) -> dict:
    message = match.message
    # J1939 sends longer messages in several frames with other identifiers.
    whole = match.source_address is None or message.length <= MOST_CLASSIC
    return {
        "length": message.length if whole else None,
        **_cycle(message),
    }


def never_sent(matchers: list[MessageMatcher], ids: list[tuple[int, bool]]) -> list[dict] | None:
    """Messages of the DBC files that the recording does not have. None: there is no DBC."""
    if not matchers:
        return None
    result = {}
    for matcher in matchers:
        sent = {id(m.message) for key in ids if (m := matcher.find(*key))}
        for message in matcher.messages:
            if id(message) in sent or not (found := matcher.find(*_key(message))):
                continue
            if found.message is not message or of(found)["length"] is None:
                continue  # a second message with the same identifier, or it is never one frame
            result.setdefault(
                _key(message),
                {
                    "can_id": message.frame_id,
                    "extended": message.is_extended_frame,
                    "name": message.name,
                    **_cycle(message),
                },
            )
    # With two DBC files, one can have what the other does not
    return [m for key, m in sorted(result.items()) if key not in set(ids)]


def _key(message: Message) -> tuple[int, bool]:
    return message.frame_id, message.is_extended_frame


def _cycle(message: Message) -> dict:
    cycle = message.cycle_time or 0
    attributes = message.dbc.attributes if message.dbc else {}
    fast = attributes[FAST_CYCLE].value if FAST_CYCLE in attributes else 0
    kind = str(message.send_type or "").replace("_", "").lower()
    return {
        "cycle_ns": round(cycle * 1e6) or None,
        "fast_ns": round(fast * 1e6) or None,
        "fixed": bool(cycle) and kind in FIXED,
    }
