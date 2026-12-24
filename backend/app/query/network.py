"""From whom to whom an Ethernet frame goes, as text."""

from ipaddress import ip_address

_VLAN_TAGS = (0x8100, 0x88A8, 0x9100)


def route(frame: bytes) -> str | None:
    """The IP addresses, or the MAC addresses of a frame without them, and the VLAN."""
    if len(frame) < 14:
        return None
    at, vlan = 12, ""
    while (kind := int.from_bytes(frame[at : at + 2])) in _VLAN_TAGS and at + 6 <= len(frame):
        vlan += f", VLAN {int.from_bytes(frame[at + 2 : at + 4]) & 0xFFF}"
        at += 4
    at += 2
    ends = [frame[6:12].hex(":"), frame[:6].hex(":")]
    first, size, header = {0x0800: (12, 4, 20), 0x86DD: (8, 16, 40)}.get(kind, (0, 0, 0))
    if size and len(frame) >= at + header:
        ends = [str(ip_address(frame[at + first + i : at + first + i + size])) for i in (0, size)]
        protocol = frame[at + (9 if size == 4 else 6)]
        later = size == 4 and int.from_bytes(frame[at + 6 : at + 8]) & 0x1FFF
        start = at + (max(4 * (frame[at] & 15), 20) if size == 4 else 40)
        if protocol in (6, 17) and not later and len(frame) >= start + 4:
            ports = [int.from_bytes(frame[start + i : start + i + 2]) for i in (0, 2)]
            ends = [
                f"[{end}]:{port}" if size == 16 else f"{end}:{port}"
                for end, port in zip(ends, ports, strict=True)
            ]
    return f"{ends[0]} → {ends[1]}{vlan}"
