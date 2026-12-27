"""From a value to the row that it means: by pointer, or by the name of a number."""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from app.parsing.tables import Table
from app.parsing.values import Cell

# The number behind these names is the row in this array. Taken from how the generators number them.
_FAMILIES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), symbol)
    for pattern, symbol in [
        (r"^CanIfConf_CanIfTxPduCfg_", "CanIf_TxPduGen_a"),
        (r"^CanIfConf_CanIfRxPduCfg_", "CanIf_Prv_RxPduConfig_tacst"),
        (r"^CanIfConf_CanIfCtrlCfg_", "CanIf_CtrlGen_a"),
        (r"^CanIfConf_canIfTrcvCfg_", "CanIf_TrcvGen_MappingTable"),
        (r"^PduRConf_PduRSrcPdu_.*_?CanIf2PduR", "PduR_CanIfRxToUp"),
        (r"^PduRConf_PduRSrcPdu_.*_?LdCom2PduR", "PduR_ldcomToLo"),
        (r"^PduRConf_PduRSrcPdu_.*_?Com2PduR", "PduR_comToLo"),
        (r"^PduRConf_PduRDestPdu_.*PduR2CanIf", "PduR_CanIfTxToUp"),
        (r"^(ComConf_ComIPdu|ComIPdu_Internal)_.*_Tx$", "Com_Prv_xTxIpduCfg_acst"),
        (r"^(ComConf_ComIPdu|ComIPdu_Internal)_.*_Rx$", "Com_Prv_xRxIpduCfg_acst"),
        (r"^DemConf_DemEventParameter_", "Dem_EvtParam_32"),
        (r"^DemConf_DemDTCClass_", "Dem_Cfg_CalibDtc_32"),
        (r"^NvMConf_NvMBlockDescriptor_", "NvM_Prv_BlockDescriptors_acst"),
        (r"^FeeConf_FeeBlockConfiguration_", "rba_FeeFs2_Prv_Cfg_BlockPropertiesTable_ast"),
        (r"^ComMConf_ComMChannel_", "ComM_ChanelList_acst"),
        (r"^WdgMConf_WdgMSupervisedEntity_", "WdgM_SupervisedEntity"),
    ]
]


@dataclass(slots=True)
class Links:
    tables: dict[str, Table]
    by_symbol: dict[str, tuple[Table, int]]
    broken: list[tuple[str, str, int]] = field(default_factory=list)  # text, file, line

    def rows(self, symbol: str) -> tuple[Table, int] | None:
        return self.by_symbol.get(symbol)

    def by_name(self, name: str, value: object) -> list | None:
        """The table and the row that a name such as CanIfConf_CanIfTxPduCfg_X means."""
        if not isinstance(value, int) or isinstance(value, bool):
            return None
        for pattern, symbol in _FAMILIES:
            if pattern.search(name):
                found = self.by_symbol.get(symbol)
                if found and 0 <= value < found[0].array_length(symbol):
                    return [found[0].id, found[1] + value]
                return None
        return None


def link(
    tables: Iterable[Table],
    number: Callable[[str], object | None],
    unresolved: Callable[[str, str, int], None],
) -> Links:
    """Adds "to" to each cell that means a row. `number` is the value of a name."""
    links = Links({}, {})
    for table in tables:
        base, count = table.id, 1
        while table.id in links.tables:
            count += 1
            table.id = f"{base}~{count}"
        links.tables[table.id] = table
        for symbol, start in table.arrays.items():
            links.by_symbol.setdefault(symbol, (table, start))
    done: set[int] = set()
    for table in links.tables.values():
        for row in table.rows:
            for cell in row.cells:
                if cell is None or id(cell) in done:
                    continue
                done.add(id(cell))  # the same text is the same cell
                _link(links, cell, table, number, unresolved)
    return links


def _link(links: Links, cell: Cell, table: Table, number, unresolved) -> None:
    line = cell.pop("at", None)
    if "a" in cell:
        name, index = cell["a"]
        found = links.by_symbol.get(name)
        if found is None:
            if line is not None:
                # Without "&", it can be a function, or a name whose header is missing
                unresolved(name, table.file, line)
            return
        cell["t"] = "address"
        length = found[0].array_length(name)
        if 0 <= index < max(length, 1):
            cell["to"] = [found[0].id, found[1] + index]
        else:
            links.broken.append((cell["r"], table.file, line or 0))
        return
    if len(names := cell.get("s", ())) == 1 and cell["t"] == "symbol":
        if target := links.by_name(names[0], cell.get("v")):
            cell["to"] = target
