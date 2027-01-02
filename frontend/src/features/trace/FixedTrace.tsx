import type { UseQueryResult } from '@tanstack/react-query'
import { localStart } from '../workspace/compare'
import { type KeyboardEvent, type MouseEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Bookmark, Frame, Group, Measurement, TraceColumn, TraceSort } from '../../api/types'
import { Spinner } from '../../shared/ui'
import { isLed, useLive } from '../live/state'
import { byteCount } from './bytes'
import { marksOf, openMark } from './marks'
import { isPinned, type Pin, pinOf, rowOf, togglePin, withPins } from './pins'
import type { Place } from './place'
import { revealBytes } from './reveal'
import { sortRows } from './sort'
import { changePlace, toggled, useTracePlace } from './state'
import { canExpand, FrameDetails, idLength, nameLength, TraceRow, TraceSheet } from './TraceRow'

const ROW = 23
const HEAD = 26

/**
 * One row per identifier and value of its multiplexer, and per PDU of a container, always at the same place, with its last frame at one time.
 * Pinned ones are above them. They come from `pinned`, because the filter does not hide them.
 */
export function FixedTrace({ m, groups, rows, pinned, pins, place, onPlace, bookmarks, sort, onSort, find, found, foundPdu, onStep, onMenu }: { m: Measurement; groups: Group[]; rows: UseQueryResult<Frame[]>; pinned: Frame[]; pins: Pin[]; place: Place | null; onPlace: (place: Place | null) => void; bookmarks: Bookmark[] | undefined; sort: TraceSort; onSort: (by: TraceColumn) => void; find: string; found: Frame | null; foundPdu: string | null; onStep: (row: Frame, back: boolean) => void; onMenu: (row: Frame, other: Frame | null, e: MouseEvent) => void }) {
  const { fixedOpen, fixedRow: selected } = useTracePlace((s) => s.place)
  const setSelected = (fixedRow: string) => changePlace({ fixedRow })
  const led = useLive(isLed)
  const body = useRef<HTMLDivElement>(null)
  const { top, rest } = useMemo(() => withPins(rows.data ?? [], pinned, pins), [rows.data, pinned, pins])
  const list = useMemo(() => [...top, ...sortRows(rest, sort)], [top, rest, sort])
  // Pinned rows also stay when the others are scrolled, but at most half of the room is for them.
  const [height, setHeight] = useState(0)
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setHeight(entry!.contentRect.height))
    observer.observe(body.current!)
    return () => observer.disconnect()
  }, [])
  const staying = Math.min(top.length, Math.floor((height - HEAD) / ROW / 2))

  // The frame that was found is there as soon as the rows of its time are.
  const shown = useRef<Frame | null>(null)
  useEffect(() => {
    // A container and its PDUs are the same frame.
    const at = found ? list.findIndex((r) => r.frame === found.frame && (r.pdu ? r.name : null) === foundPdu) : -1
    if (at < 0 || shown.current === found) return
    shown.current = found
    setSelected(rowOf(list[at]!))
    const item = body.current?.querySelectorAll('.trace-item > .trace-row')[at]
    item?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    if (item) revealBytes(body.current!, item)
  }, [found, foundPdu, list])

  // In a session, somebody else has chosen the row.
  const there = !!rows.data
  const opened = selected !== null && fixedOpen.includes(selected)
  useEffect(() => {
    const at = led && there ? list.findIndex((r) => rowOf(r) === selected) : -1
    if (at >= 0) body.current?.querySelectorAll('.trace-item > .trace-row')[at]?.scrollIntoView({ block: opened ? 'start' : 'nearest', inline: 'nearest' }) // the signals are below it
  }, [led, selected, opened, there])

  function toggle(row: Frame) {
    if (!canExpand(row)) return
    changePlace({ fixedOpen: toggled(fixedOpen, rowOf(row)) })
  }
  function onKey(e: KeyboardEvent) {
    if ((e.target as Element).closest('.frame-details') && !e.altKey) return // a button there
    const index = list.findIndex((r) => rowOf(r) === selected)
    if (index < 0) return
    if (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) onStep(list[index]!, e.key === 'ArrowUp')
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const to = index + (e.key === 'ArrowDown' ? 1 : -1)
      if (list[to]) {
        setSelected(rowOf(list[to]))
        body.current?.querySelectorAll('.trace-item > .trace-row')[to]?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      }
    } else if (e.key === 'Enter' || e.key === ' ') toggle(list[index]!)
    else return
    e.preventDefault()
  }

  return (
    <div className="trace-body" ref={body} style={{ scrollPaddingTop: HEAD + ROW * Math.max(staying, 0) }} role="grid" aria-rowcount={list.length} tabIndex={0} onKeyDown={onKey}>
      <TraceSheet groups={groups} bytes={Math.max(0, ...list.map((r) => byteCount(r.data)))} names={Math.max(0, ...list.map(nameLength))} ids={Math.max(0, ...list.map(idLength))} fixed sort={sort} onSort={onSort}>
        {list.map((row, i) => {
          const key = rowOf(row)
          const expanded = fixedOpen.includes(key) && canExpand(row)
          const marks = marksOf(row, bookmarks)
          return (
            <div key={key} className={`trace-item ${i < top.length ? 'pinned' : ''} ${i === top.length - 1 ? 'last' : ''}`}>
              <TraceRow row={row} start={localStart(m)} fixed place={place} pinned={isPinned(pins, row)} onPin={pinOf(row) ? () => togglePin(row) : undefined} top={i < staying ? HEAD + ROW * i : undefined} previous={row.previous} find={find} selected={key === selected} expanded={expanded} marks={marks} mine={m.mine} onMark={() => openMark(row, marks.here, m.mine)}
                onSelect={() => setSelected(key)} onMenu={(e) => onMenu(row, list.find((r) => rowOf(r) === selected) ?? null, e)} onToggle={() => toggle(row)} />
              {expanded && <FrameDetails m={m} row={row} previous={row.previous} find={find} groups={groups} place={place} onPlace={onPlace} />}
            </div>
          )
        })}
      </TraceSheet>
      {!rows.data && !rows.error && <Spinner label="Reading" />}
      {rows.data && !list.length && <p className="empty">No frame up to this time matches.</p>}
    </div>
  )
}
