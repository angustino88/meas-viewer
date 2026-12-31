import { keepPreviousData, queryOptions, useQuery } from '@tanstack/react-query'
import { type CSSProperties, type MouseEvent, type ReactNode, useMemo } from 'react'
import { api } from '../../api/client'
import type { ContainedPdu, DecodedValue, Frame, Group, Measurement, TraceColumn, TraceSort } from '../../api/types'
import { channelName, idText } from '../../shared/buses'
import { formatCount, formatValue } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useColumnsMenu } from '../analysis/ChosenList'
import { Border } from '../analysis/RowList'
import { type Resizing, useResized, useWidths } from '../analysis/widths'
import { useWorkspace } from '../workspace/store'
import { byteCount, dataRuns, dataWidth, ROW_BYTES, rowData, type Run } from './bytes'
import { cellText, type ColumnKey, COLUMNS, gridText, isSortable, split, TRACE, useColumns, widths } from './columns'
import { foundBytes } from './pattern'
import { type Marks, markText } from './marks'
import { digitsOf, messageOf, type Place, placeIn, placeText } from './place'
import { besideName, groupOf, nameText, pduGroup, pduName } from './row'

/** Characters in the column of the message. */
export const nameLength = (row: Frame | undefined) => (row ? nameText(row).length : 0)
/** And of the identifier. */
export const idLength = (row: Frame | undefined) => (row ? idText(row).length : 0)

/** Header and rows, as wide as the longest data, so that all of it can be scrolled to. */
export function TraceSheet({ groups, bytes, names, ids, fixed = false, sort, onSort, children }: { groups: Group[]; bytes: number; names: number; ids: number; fixed?: boolean; sort: TraceSort; onSort: (by: TraceColumn) => void; children: ReactNode }) {
  const shown = useColumns((s) => s.shown)
  const [naming, rest, usualNaming, usualRest] = useMemo(() => { const [a, b] = split(shown, fixed); return [a, b, widths(a), widths(b, true)] }, [shown, fixed])
  const left = useResized(TRACE.name, naming, usualNaming)
  const right = useResized(TRACE.name, rest, usualRest)
  const cut = useWidths((s) => s.widths['trace.data'] !== undefined || s.widths['trace.text'] !== undefined)
  const { menu, onHeadMenu } = useColumnsMenu(TRACE)
  const messages = groups.filter((g) => g.kind === 'decoded')
  const j1939 = messages.some((g) => g.name.includes('(SA 0x'))
  const longest = Math.max(names, Math.max(0, ...messages.map((g) => g.name.length)) + (j1939 ? 16 : 0))
  const head = (resizing: Resizing, rows: string, before: number) => (key: ColumnKey, at: number) => {
    const { label, right } = COLUMNS[key]
    const about = key === 'cycle' ? `${COLUMNS.cycle.about}${fixed ? ', and the same value of its multiplexer' : ': its cycle time'}` : COLUMNS[key].about
    const on = sort?.by === key
    return (
      <span key={key} role="columnheader" className={right && 'right'} title={isSortable(key) ? undefined : about} aria-sort={on ? (sort.down ? 'descending' : 'ascending') : undefined}>
        {isSortable(key) ? (
          <button type="button" className="sort" title={[about, 'Click to sort. The third click goes back to the usual order'].filter(Boolean).join('.\n')} onClick={() => onSort(key)}>
            {label}{on && <Icon name={sort.down ? 'down' : 'up'} size={11} />}
          </button>
        ) : <span>{label}</span>}
        <Border name={label} at={at} resizing={resizing} rows={rows} before={before} />
      </span>
    )
  }
  const style = {
    '--message': `${Math.min(Math.max(longest + 1, 9), 40)}ch`, '--chars': dataWidth(Math.min(bytes, ROW_BYTES)) + (bytes > ROW_BYTES ? 12 : 0), '--bytes': Math.min(bytes, ROW_BYTES), '--id': ids,
    '--naming': gridText(left.columns), '--rest': gridText(right.columns),
  } as CSSProperties
  return (
    <div className={`trace-sheet ${fixed ? 'fixed' : ''} ${cut ? 'cut' : ''}`} style={style}>
      <div className="trace-row trace-head" role="row" onContextMenu={onHeadMenu}>
        <div className="trace-id"><i className="trace-lead" />{naming.map(head(left.resizing, '.trace-item .trace-id', fixed ? 3 : 2))}</div>
        <div className="trace-rest">{rest.map(head(right.resizing, '.trace-item .trace-rest', 0))}</div>
      </div>
      {children}
      {menu}
    </div>
  )
}

/** Whether there is more to see than the row shows. */
export const canExpand = (row: Frame) => !row.error && (!!row.name || byteCount(row.data) > 8)

interface RowProps {
  row: Frame
  start: string | null // when the recording began
  fixed?: boolean // there is no row above
  previous?: string | null // data to compare with
  find?: string // bytes to mark
  place?: Place | null // of a signal, to mark too
  selected: boolean // alone, or with others
  marked?: boolean // the second one, to measure the time between them
  expanded: boolean
  marks: Marks
  mine: boolean // bookmarks can be changed
  onMark: () => void
  onSelect: (e: MouseEvent) => void
  onMenu: (e: MouseEvent) => void
  onToggle: () => void
  pinned?: boolean
  onPin?: () => void
  top?: number // the place of a pinned row that stays in view, in pixels
}

export function TraceRow({ row, start, fixed = false, previous = null, find = '', place = null, selected, marked = false, expanded, marks, mine, onMark, onSelect, onMenu, onToggle, pinned = false, onPin, top }: RowProps) {
  const [naming, rest] = split(useColumns((s) => s.shown), fixed)
  const cell = (key: ColumnKey) => {
    const text = cellText(row, key, start)
    if (key === 'data') return <span key={key} className="data"><Data row={row} previous={previous} find={find} place={place} /></span>
    if (key === 'text') return <span key={key} className="data">{text.slice(0, ROW_BYTES)}</span>
    if (key === 'name') return <span key={key} className="message" title={text || undefined}>{row.name ?? row.route}{row.name && besideName(row) && <em> {besideName(row)}</em>}</span>
    const hint = key === 'id' && row.error && row.can_id ? 'As recorded by the logger. It can be wrong when the error was in the identifier itself.'
      : key === 'channel' ? channelName(row.channel) : key === 'type' ? row.error_type ?? undefined : key === 'comment' ? row.comment ?? undefined : key === 'sender' ? text || undefined : undefined
    return <span key={key} className={COLUMNS[key].right && 'right'} title={hint}>{text}</span>
  }
  return (
    <div role="row" aria-selected={selected} aria-expanded={expanded} style={top === undefined ? undefined : { top }}
      className={`trace-row ${selected || marked ? 'selected' : ''} ${row.error ? 'is-error' : ''} ${top === undefined ? '' : 'stays'}`}
      onMouseDown={(e) => { if (e.shiftKey || e.ctrlKey || e.metaKey || e.detail > 1) e.preventDefault() }} // otherwise it selects text
      onClick={onSelect} onDoubleClick={onToggle} onContextMenu={onMenu}>
      <div className="trace-id">
        <span className={`trace-mark ${marks.during ? 'during' : ''}`} title={markText(marks.here, mine) || undefined} onDoubleClick={(e) => { e.stopPropagation(); onMark() }}>
          {marks.here.length ? <i role="img" aria-label={`Bookmark: ${marks.here.map((b) => b.text).join('; ')}`}><Icon name="bookmark" size={13} /></i> : mine && <Icon name="bookmark" size={13} />}
        </span>
        <button type="button" className="expander" aria-label={expanded ? 'Hide details' : 'Show details'} tabIndex={-1}
          disabled={!canExpand(row)} onClick={(e) => { e.stopPropagation(); onToggle() }}>
          {canExpand(row) && <Icon name={expanded ? 'down' : 'right'} size={13} />}
        </button>
        {onPin && (
          <button type="button" className={`pin ${pinned ? 'on' : ''}`} aria-pressed={pinned} tabIndex={-1} aria-label={pinned ? 'Unpin' : 'Pin at the top'} title={pinned ? 'Unpin' : 'Pin at the top. The row stays there with every filter'}
            onClick={(e) => { e.stopPropagation(); onPin() }} onDoubleClick={(e) => e.stopPropagation()}><Icon name="pin" size={13} /></button>
        )}
        {naming.map(cell)}
      </div>
      <div className="trace-rest">{rest.map(cell)}</div>
    </div>
  )
}

function Data({ row, previous, find, place }: { row: Frame; previous: string | null; find: string; place: Place | null }) {
  const bits = placeIn(row, place)
  const data = rowData(row.data)
  const runs = dataRuns(data, previous, find ? foundBytes(data, find) : undefined, bits && digitsOf(bits))
  const text = (r: Run, i: number) => {
    const name = look(previous !== null, r.changed, r.found)
    return name ? <span key={i} className={name}>{r.text}</span> : r.text
  }
  // One box around a signal, also when only some of its bytes changed.
  const parts: { placed: boolean; runs: Run[] }[] = []
  for (const r of runs) {
    if (!!r.placed === parts.at(-1)?.placed) parts.at(-1)!.runs.push(r)
    else parts.push({ placed: !!r.placed, runs: [r] })
  }
  return (
    <>
      {row.error_place ? `in the ${row.error_place} ` : ''}
      {parts.map((part, i) => <span key={i} className={part.placed ? 'placed' : undefined}>{part.runs.map(text)}</span>)}
      {data !== row.data && <span className="muted" title="All bytes are in the details of the frame"> +{formatCount(byteCount(row.data) - ROW_BYTES)} bytes</span>}
    </>
  )
}

const look = (compared: boolean, changed: boolean, found = false) => [compared && (changed ? 'changed' : 'same'), found && 'byte-found'].filter(Boolean).join(' ') || undefined

export function FrameDetails({ m, row, previous = null, find = '', groups, place, onPlace }: { m: Measurement; row: Frame; previous?: string | null; find?: string; groups: Group[]; place: Place | null; onPlace: (place: Place | null) => void }) {
  return (
    <div className="frame-details">
      {byteCount(row.data) > 8 && <FrameBytes data={row.data} previous={previous} find={find} bits={placeIn(row, place)} />}
      {row.name && <FrameSignals m={m} row={row} groups={groups} place={place} onPlace={onPlace} />}
    </div>
  )
}

/** All bytes in lines of 16, with their numbers. */
export function FrameBytes({ data, previous, find = '', bits, width = 16 }: { data: string; previous: string | null; find?: string; bits?: Place['bits']; width?: number }) {
  const placed = digitsOf(bits ?? [])
  const found = foundBytes(data, find)
  const bytes = data.split(' ')
  const old = previous?.split(' ')
  const columns = Array.from({ length: width }, (_, i) => i)
  return (
    <table className="frame-bytes">
      <thead><tr><th>Byte</th>{columns.map((i) => <th key={i}>{i}</th>)}</tr></thead>
      <tbody>
        {Array.from({ length: Math.ceil(bytes.length / width) }, (_, line) => line * width).map((start) => (
          <tr key={start}>
            <th>{start}</th>
            {columns.map((i) => <td key={i} className={look(!!old, bytes[start + i] !== old?.[start + i], found[start + i])}>{digits(bytes[start + i], placed[start + i])}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

const digits = (byte: string | undefined, placed: [boolean, boolean] | undefined) =>
  byte && placed && !(placed[0] && placed[1]) ? [...byte].map((digit, i) => (placed[i] ? <span key={i} className="placed">{digit}</span> : digit)) : byte && placed ? <span className="placed">{byte}</span> : byte

/** With their row: its PDUs belong to these signals. */
export const signalsOf = (m: Measurement, row: Frame) => queryOptions({ queryKey: ['frames', m.id, 'signals', row.frame, row.pdu?.first], queryFn: async () => ({ row, list: await api.frameSignals(m.id, row) }), staleTime: Infinity })

function FrameSignals({ m, row, groups, place, onPlace }: { m: Measurement; row: Frame; groups: Group[]; place: Place | null; onPlace: (place: Place | null) => void }) {
  const plotted = useWorkspace((s) => s.signals)
  // In fixed position the frame changes under an open row: its old values stay until the new ones are there.
  const values = useQuery({ ...signalsOf(m, row), placeholderData: keepPreviousData })
  if (values.error) return <Notice tone="error">{values.error.message}</Notice>
  if (!values.data) return <Spinner label="Decoding" />
  const { list, row: { pdus } } = values.data
  if (!list.length && !pdus) return <p className="muted small">This frame is too short to contain a signal.</p>
  if (!list.length && !pdus?.length) return <p className="muted small">This container has no PDU.</p>

  const message = messageOf(row)
  const signalRow = (v: DecodedValue, group: Group | undefined) => {
    const signal = group?.signals.find((s) => s.name === v.name)
    const key = v.pdu === null || row.pdu ? v.name : `${v.pdu}/${v.name}` // two PDUs can have a signal of this name
    const on = place?.message === message && place.signal === key
    return (
      <tr key={key} className={on ? 'on' : ''} title="Click to see where it is in the data" onClick={() => onPlace(on ? null : { message, signal: key, bits: v.place })}>
        <td><button type="button" aria-pressed={on}>{v.name}</button></td>
        <td className="right number">{v.text ?? formatValue(v.value)}</td>
        <td className="muted">{v.unit}</td>
        <td className="muted number">raw {v.raw}</td>
        <td className="muted">{placeText(v.place)}</td>
        <td>{signal && group && !plotted[signal.id] && <button type="button" className="link" onClick={(e) => { e.stopPropagation(); useWorkspace.getState().add(signal, group) }}>Draw</button>}</td>
      </tr>
    )
  }
  const own = groupOf(row, groups)
  return (
    <table className="frame-signals">
      <tbody>{(pdus ? list.filter((v) => v.pdu === null) : list).map((v) => signalRow(v, own))}</tbody>
      {pdus?.map((pdu, i) => {
        const inside = list.filter((v) => v.pdu === i)
        const group = pduGroup(pdu.name, row, groups)
        return (
          <tbody key={i} className="pdu">
            <tr>
              <th scope="rowgroup" colSpan={6}>
                {pduName(pdu)} <span className="muted">{[pdu.name && pdu.header !== null && `ID 0x${pdu.header.toString(16).toUpperCase()}`, bytesText(pdu), !pdu.name ? 'not in the ARXML file' : !inside.length && 'no signals'].filter(Boolean).join(' · ')}</span>
              </th>
            </tr>
            {inside.map((v) => signalRow(v, group))}
          </tbody>
        )
      })}
    </table>
  )
}

const bytesText = ({ first, length }: ContainedPdu) => (length > 1 ? `byte ${first}–${first + length - 1}` : length ? `byte ${first}` : 'no data')
