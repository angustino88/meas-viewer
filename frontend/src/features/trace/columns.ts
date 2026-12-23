import { create } from 'zustand'
import type { Frame, TraceColumn } from '../../api/types'
import { busOf, channelShort, idText, LIN } from '../../shared/buses'
import { formatClock, formatSeconds } from '../../shared/format'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import { byteCount, dlcCode, plainText } from './bytes'
import { frameType, nameText } from './row'

export type ColumnKey = TraceColumn | 'clock' | 'sender' | 'text' | 'comment'
type Sortable = { [K in ColumnKey]: K extends TraceColumn ? K : never }[ColumnKey]

interface Column {
  label: string // in the header
  name: string // in the menu
  about?: string
  width: string
  right?: true
  usual?: true // shown until the user chooses something else
  always?: true
}

/** All columns in their order. The first ones stay in place when the data is scrolled sideways. */
const NAMING: ColumnKey[] = ['time', 'clock', 'gap', 'cycle', 'channel', 'id', 'name']
export const COLUMNS: Record<ColumnKey, Column> = {
  time: { label: 'Time (s)', name: 'Time since the start', width: '104px', right: true, usual: true, always: true },
  clock: { label: 'Date and time', name: 'Date and time', about: 'Start of the recording and the time of the frame', width: '176px', right: true },
  gap: { label: 'Δt (ms)', name: 'Δt: since the frame before', about: 'Time since the frame before, of any ID that passes the filter', width: '74px', right: true, usual: true },
  cycle: { label: 'Δt ID (ms)', name: 'Δt ID: cycle time', about: 'Time since the frame before with the same ID', width: '78px', right: true, usual: true },
  channel: { label: 'Ch', name: 'Channel', about: 'Channel. L: LIN, F: FlexRay, E: Ethernet, P: PDUs in the frames of Ethernet', width: '28px', right: true, usual: true },
  id: { label: 'ID', name: 'ID', width: 'max(84px, var(--id) * var(--mono-width))', usual: true, always: true },
  name: { label: 'Message', name: 'Message', width: 'var(--message, 9ch)', usual: true },
  sender: { label: 'Send node', name: 'Send node', about: 'The ECU that sends the message, from the DBC or ARXML file', width: '96px' },
  direction: { label: 'Dir', name: 'Direction', about: 'Direction', width: '26px', usual: true },
  type: { label: 'Type', name: 'Type', width: '76px', usual: true },
  dlc: { label: 'DLC', name: 'DLC', about: 'Code in the frame: 9 to 15 stand for 12 to 64 bytes', width: '28px', right: true, usual: true },
  length: { label: 'Len', name: 'Length', about: 'Number of bytes', width: '32px', right: true, usual: true },
  data: { label: 'Data', name: 'Data', width: 'max(190px, var(--chars) * var(--mono-width))', usual: true },
  text: { label: 'Text', name: 'Data as text', about: 'The data as ASCII text. A dot is a byte that is no character', width: 'max(60px, var(--bytes) * var(--mono-width))' },
  comment: { label: 'Comment', name: 'Comment of the database', about: 'What the DBC or ARXML file says about the message', width: '320px' },
}
export const isSortable = (key: ColumnKey): key is Sortable => !['clock', 'sender', 'text', 'comment'].includes(key)

const ALL = Object.keys(COLUMNS) as ColumnKey[]
export const USUAL = ALL.filter((key) => COLUMNS[key].usual)

const SAVED = 'trace-columns'
export const readColumns = (keys: unknown): ColumnKey[] =>
  (Array.isArray(keys) ? ALL.filter((key) => COLUMNS[key].always || keys.includes(key)) : USUAL)

/** The columns that the user wants to see, in every recording. */
export const useColumns = create<{ shown: ColumnKey[] }>()(() => ({ shown: readColumns(readSetting(SAVED)) }))
onSetting(SAVED, () => useColumns.setState({ shown: readColumns(readSetting(SAVED)) }))

export function setColumns(keys: ColumnKey[]) {
  const shown = ALL.filter((key) => COLUMNS[key].always || keys.includes(key))
  useColumns.setState({ shown })
  saveSetting(SAVED, shown)
}

/** Those on the left, which stay in place, and the others. In fixed position no row is the frame before. */
export function split(shown: ColumnKey[], fixed: boolean): [ColumnKey[], ColumnKey[]] {
  const some = shown.filter((key) => !fixed || key !== 'gap')
  return [some.filter((key) => NAMING.includes(key)), some.filter((key) => !NAMING.includes(key))]
}

/** For CSS. The last column takes the room that is left. */
export const widths = (keys: ColumnKey[], last = false) =>
  keys.map((key, i) => (last && i === keys.length - 1 ? `minmax(${COLUMNS[key].width}, 1fr)` : COLUMNS[key].width)).join(' ')

const inMs = (ns: number | null | undefined) => (ns == null ? '' : (ns / 1e6).toFixed(3))

/** What a cell says. `start` is the time at which the recording begins, in ns. */
export function cellText(row: Frame, key: ColumnKey, start: string | null): string {
  switch (key) {
    case 'time': return formatSeconds(row.t_ns)
    case 'clock': return start === null ? '' : formatClock(start, row.t_ns)
    case 'gap': return inMs(row.gap_ns)
    case 'cycle': return inMs(row.cycle_ns)
    case 'channel': return channelShort(row.channel)
    case 'id': return row.error && !row.can_id ? '' : idText(row)
    case 'name': return nameText(row)
    case 'sender': return row.sender ?? ''
    case 'direction': return row.rx ? 'Rx' : 'Tx'
    case 'type': return frameType(row)
    case 'dlc': return busOf(row.channel) > LIN ? '' : String(dlcCode(row.dlc, row.fd)) // the others have only a length
    case 'length': return String(byteCount(row.data))
    case 'data': return row.data
    case 'text': return plainText(row.data)
    case 'comment': return row.comment?.replace(/\s+/g, ' ') ?? ''
  }
}

/** A row for a table in another program, with the columns that are shown. */
export const rowText = (row: Frame, shown: ColumnKey[], start: string | null) => shown.map((key) => cellText(row, key, start)).join('\t')
