"""The modules of the basic software, and which files belong to them."""

import re
from pathlib import PurePosixPath

GROUPS = [
    "CAN", "Communication", "Ethernet", "Diagnostics", "Memory", "System", "Security", "Other",
]  # fmt: skip

# Name: group, what it does
MODULES: dict[str, tuple[str, str]] = {
    "CanIf": ("CAN", "CAN Interface: PDUs, hardware objects and controllers"),
    "CanSM": ("CAN", "CAN State Manager: networks and bus-off recovery"),
    "CanTp": ("CAN", "CAN Transport Layer: segmented messages (ISO 15765-2)"),
    "CanTrcv": ("CAN", "CAN transceiver driver"),
    "CanTSyn": ("CAN", "Time synchronization over CAN"),
    "Can": ("CAN", "CAN driver"),
    "ComM": ("Communication", "Communication Manager: channels and users"),
    "Com": ("Communication", "Signals and I-PDUs"),
    "LdCom": ("Communication", "Large data COM"),
    "IpduM": ("Communication", "I-PDU Multiplexer: container PDUs"),
    "PduR": ("Communication", "PDU Router: from which module to which module a PDU goes"),
    "E2E": ("Communication", "End-to-end protection library"),
    "E2EXf": ("Communication", "End-to-end transformer"),
    "Xcp": ("Communication", "Measurement and calibration protocol"),
    "EthIf": ("Ethernet", "Ethernet Interface"),
    "EthSM": ("Ethernet", "Ethernet State Manager"),
    "EthTSyn": ("Ethernet", "Time synchronization over Ethernet"),
    "EthTrcv": ("Ethernet", "Ethernet transceiver driver"),
    "Eth": ("Ethernet", "Ethernet driver"),
    "TcpIp": ("Ethernet", "TCP/IP stack"),
    "SoAd": ("Ethernet", "Socket Adaptor"),
    "DoIP": ("Ethernet", "Diagnostics over IP (ISO 13400)"),
    "Dem": ("Diagnostics", "Diagnostic Event Manager: events, DTCs and debouncing"),
    "Dcm": ("Diagnostics", "Diagnostic Communication Manager: services, sessions and DIDs"),
    "FiM": ("Diagnostics", "Function Inhibition Manager"),
    "Det": ("Diagnostics", "Default Error Tracer"),
    "Dlt": ("Diagnostics", "Diagnostic Log and Trace"),
    "NvM": ("Memory", "NVRAM Manager: blocks"),
    "Fee": ("Memory", "Flash EEPROM Emulation"),
    "MemIf": ("Memory", "Memory Abstraction Interface"),
    "WdgM": ("System", "Watchdog Manager"),
    "WdgIf": ("System", "Watchdog Interface"),
    "StbM": ("System", "Synchronized Time-Base Manager"),
    "EcuM": ("System", "ECU State Manager"),
    "BswM": ("System", "BSW Mode Manager: rules and actions"),
    "KeyM": ("Security", "Key Manager"),
    "Csm": ("Security", "Crypto Service Manager"),
    "CryIf": ("Security", "Crypto Interface"),
    "Crypto": ("Security", "Crypto driver"),
    "SecOC": ("Security", "Secure Onboard Communication"),
}
_BY_LOWER = {name.lower(): name for name in MODULES}
_VENDOR_GROUPS = {"dem": "Diagnostics", "fee": "Memory", "mem": "Memory", "eth": "Ethernet"}

# Code, types and templates between the generated files. They can be included, but say nothing.
_NOT_CONFIGURATION = re.compile(
    r"(MemMap|_Cfg_(Time|SchM|RandNum)|_Integn|_Timer)\.[ch]$"
    r"|^(Rte|SchM|Std|Platform|Compiler|ComStack|Crc|Os|Bsw)[_.]|^ComM_Main\.",
    re.I,
)


def module_of(path: str) -> str | None:
    """The module that a generated file belongs to. None: it is not configuration."""
    name = PurePosixPath(path).name
    if _NOT_CONFIGURATION.search(name):
        return None
    match = re.match(r"(rba_[A-Za-z0-9]+|[A-Za-z][A-Za-z0-9]*)", name)
    if not match:
        return None
    base = match[1]
    if base.lower().startswith("xcpon"):
        return "Xcp"
    return _BY_LOWER.get(base.lower(), base)


def about(module: str) -> tuple[str, str]:
    if module in MODULES:
        return MODULES[module]
    if module.startswith("rba_"):
        return _VENDOR_GROUPS.get(module[4:7].lower(), "Other"), "Part of the vendor"
    return "Other", ""


def order(module: str) -> tuple[int, int, str]:
    names = list(MODULES)
    place = names.index(module) if module in MODULES else len(names)
    return GROUPS.index(about(module)[0]), place, module
