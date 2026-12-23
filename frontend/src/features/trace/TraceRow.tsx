import { keepPreviousData, useQuery } from '@tanstack/react-query'
import type { CSSProperties, MouseEvent, ReactNode } from 'react'
import { api } from '../../api/client'
import type { DecodedValue, Frame, Group, Measurement, TraceColumn, TraceSort } from '../../api/types'
import { formatCanId, formatSeconds, formatValue } from '../../shared/format'
import { Icon, Notice, Spinner } from '../../shared/ui'
import { useWorkspace } from '../workspace/store'
import { byteCount, dataRuns, dataWidth, dlcCode } from './bytes'
import { foundBytes } from './pattern'

/** Header and rows, as wide as the longest data, so that all of it can be scrolled to. */
export function TraceSheet({ groups, bytes, fixed = false, sort, onSort, children }: { groups: Group[]; bytes: number; fixed?: boolean; sort: TraceSort; onSort: (by: TraceColumn) => void; children: ReactNode }) {
  const messages = groups.filter((g) => g.source?.startsWith('CAN '))
  const j1939 = messages.some((g) => g.name.includes('(SA 0x'))
  const longest = Math.max(0, ...messages.map((g) => g.name.length)) + (j1939 ? 16 : 0)
  const head = (by: TraceColumn, label: string, about?: string) => {
    const on = sort?.by === by
    return (
      <span role="columnheader" className={by === 'data' ? 'data' : undefined} aria-sort={on ? (sort.down ? 'descending' : 'ascending') : undefined}>
        <button type="button" className="sort" title={[about, 'Click to sort. The third click goes back to the usual order'].filter(Boolean).join('.\n')} onClick={() => onSort(by)}>
          {label}{on && <Icon name={sort.down ? 'down' : 'up'} size={11} />}
        </button>
        {by === 'data' && <i />}
      </span>
    )
  }
  const style = { '--message': `${Math.min(Math.max(longest + 1, 9), 40)}ch`, '--chars': dataWidth(bytes) } as CSSProperties
  return (
    <div className={`trace-sheet ${fixed ? 'fixed' : ''}`} style={style}>
      <div className="trace-row trace-head" role="row">
        <div className="trace-id">
          <span />{head('time', 'Time (s)')}
          {!fixed && head('gap', 'Δt (ms)', 'Time since the frame before, of any ID that passes the filter')}
          {head('cycle', 'Δt ID (ms)', 'Time since the frame before with the same ID: its cycle time')}
          {head('channel', 'Ch', 'CAN channel')}{head('id', 'ID')}{head('name', 'Message')}
        </div>
        <div className="trace-rest">
          {head('direction', 'Dir', 'Direction')}{head('type', 'Type')}{head('dlc', 'DLC', 'Code in the frame: 9 to 15 stand for 12 to 64 bytes')}{head('length', 'Len', 'Number of bytes')}
          {head('data', 'Data')}
        </div>
      </div>
      {children}
    </div>
  )
}

/** Whether there is more to see than the row shows. */
export const canExpand = (row: Frame) => !row.error && (!!row.name || byteCount(row.data) > 8)

interface RowProps {
  row: Frame
  fixed?: boolean // there is no row above
  previous?: string | null // data to compare with
  find?: string // bytes to mark
  selected: boolean
  marked?: boolean // the second one, to measure the time between them
  expanded: boolean
  onSelect: (e: MouseEvent) => void
  onToggle: () => void
}

export function TraceRow({ row, fixed = false, previous = null, find = '', selected, marked = false, expanded, onSelect, onToggle }: RowProps) {
  return (
    <div role="row" aria-selected={selected} aria-expanded={expanded}
      className={`trace-row ${selected || marked ? 'selected' : ''} ${row.error ? 'is-error' : ''}`}
      onMouseDown={(e) => { if (e.shiftKey || e.detail > 1) e.preventDefault() }} // otherwise it selects text
      onClick={onSelect} onDoubleClick={onToggle}>
      <div className="trace-id">
        <button type="button" className="expander" aria-label={expanded ? 'Hide details' : 'Show details'} tabIndex={-1}
          disabled={!canExpand(row)} onClick={(e) => { e.stopPropagation(); onToggle() }}>
          {canExpand(row) && <Icon name={expanded ? 'down' : 'right'} size={13} />}
        </button>
        <span>{formatSeconds(row.t_ns)}</span>
        {!fixed && <span>{inMs(row.gap_ns)}</span>}
        <span>{inMs(row.cycle_ns)}</span>
        <span>{row.channel}</span>
        <span title={row.error && row.can_id ? 'As recorded by the logger. It can be wrong when the error was in the identifier itself.' : undefined}>{row.error && !row.can_id ? '' : formatCanId(row.can_id, row.extended)}</span>
        <span className="message" title={row.name ?? undefined}>{row.name}{row.j1939 && <em> {j1939Text(row.j1939)}</em>}</span>
      </div>
      <div className="trace-rest">
        <span>{row.rx ? 'Rx' : 'Tx'}</span>
        <span title={row.error_type ?? undefined}>{frameType(row)}</span>
        <span>{dlcCode(row.dlc, row.fd)}</span>
        <span>{byteCount(row.data)}</span>
        <span className="data">
          {row.error_place ? `in the ${row.error_place} ` : ''}
          {dataRuns(row.data, previous, find ? foundBytes(row.data, find) : undefined).map((r, i) => (
            previous === null && !r.found ? r.text : <span key={i} className={look(previous !== null, r.changed, r.found)}>{r.text}</span>
          ))}
        </span>
      </div>
    </div>
  )
}

const look = (compared: boolean, changed: boolean, found = false) => [compared && (changed ? 'changed' : 'same'), found && 'byte-found'].filter(Boolean).join(' ') || undefined
const inMs = (ns: number | null | undefined) => (ns == null ? '' : (ns / 1e6).toFixed(3))
const hex2 = (n: number) => n.toString(16).toUpperCase().padStart(2, '0')
const j1939Text = (j: NonNullable<Frame['j1939']>) =>
  `PGN ${j.pgn} · from ${hex2(j.source)}${j.destination === null ? '' : ` to ${hex2(j.destination)}`}`

function frameType(row: Frame): string {
  if (row.error) return row.error_type ?? 'Error'
  if (row.remote) return 'Remote'
  if (!row.fd) return 'CAN'
  return ['FD', row.brs && 'BRS', row.esi && 'ESI'].filter(Boolean).join(' ')
}

export function FrameDetails({ m, row, previous = null, find = '', groups }: { m: Measurement; row: Frame; previous?: string | null; find?: string; groups: Group[] }) {
  return (
    <div className="frame-details">
      {byteCount(row.data) > 8 && <FrameBytes data={row.data} previous={previous} find={find} />}
      {row.name && <FrameSignals m={m} row={row} groups={groups} />}
    </div>
  )
}

/** All bytes in lines of 16, with their numbers. */
function FrameBytes({ data, previous, find }: { data: string; previous: string | null; find: string }) {
  const found = foundBytes(data, find)
  const bytes = data.split(' ')
  const old = previous?.split(' ')
  const columns = Array.from({ length: 16 }, (_, i) => i)
  return (
    <table className="frame-bytes">
      <thead><tr><th>Byte</th>{columns.map((i) => <th key={i}>{i}</th>)}</tr></thead>
      <tbody>
        {Array.from({ length: Math.ceil(bytes.length / 16) }, (_, line) => line * 16).map((start) => (
          <tr key={start}>
            <th>{start}</th>
            {columns.map((i) => <td key={i} className={look(!!old, bytes[start + i] !== old?.[start + i], found[start + i])}>{bytes[start + i]}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function FrameSignals({ m, row, groups }: { m: Measurement; row: Frame; groups: Group[] }) {
  const plotted = useWorkspace((s) => s.signals)
  // In fixed position the frame changes under an open row: its old values stay until the new ones are there.
  const values = useQuery({ queryKey: ['frames', m.id, 'signals', row.frame], queryFn: () => api.frameSignals(m.id, row.frame), staleTime: Infinity, placeholderData: keepPreviousData })
  if (values.error) return <Notice tone="error">{values.error.message}</Notice>
  if (!values.data) return <Spinner label="Decoding" />
  if (!values.data.length) return <p className="muted small">This frame is too short to contain a signal.</p>

  const name = row.j1939 ? `${row.name} (SA 0x${hex2(row.j1939.source)})` : row.name
  const group = groups.find((g) => g.name === name && g.source === `CAN ${row.channel}`)
  function plot(v: DecodedValue) {
    const signal = group?.signals.find((s) => s.name === v.name)
    if (signal && group) useWorkspace.getState().add(signal, group)
  }
  return (
    <table className="frame-signals">
      <tbody>
        {values.data.map((v) => {
          const signal = group?.signals.find((s) => s.name === v.name)
          return (
            <tr key={v.name}>
              <td>{v.name}</td>
              <td className="right number">{v.text ?? formatValue(v.value)}</td>
              <td className="muted">{v.unit}</td>
              <td className="muted number">raw {v.raw}</td>
              <td>{signal && !plotted[signal.id] && <button type="button" className="link" onClick={() => plot(v)}>Draw</button>}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
