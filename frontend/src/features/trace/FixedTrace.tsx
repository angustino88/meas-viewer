import type { UseQueryResult } from '@tanstack/react-query'
import { type KeyboardEvent, type MouseEvent, useEffect, useMemo, useRef, useState } from 'react'
import type { Bookmark, Frame, Group, Measurement, TraceColumn, TraceSort } from '../../api/types'
import { Spinner } from '../../shared/ui'
import { byteCount } from './bytes'
import { marksOf, openMark } from './marks'
import { revealBytes } from './reveal'
import { sortRows } from './sort'
import { canExpand, FrameDetails, nameLength, TraceRow, TraceSheet } from './TraceRow'

/** What a row stands for. The frame in it changes with the time. */
const rowOf = (r: Frame) => [r.channel, r.can_id, r.extended, r.rx, r.error, r.page].join('/')

/** One row per identifier and value of its multiplexer, always at the same place, with its last frame at one time. */
export function FixedTrace({ m, groups, rows, bookmarks, sort, onSort, find, found, onStep, onMenu }: { m: Measurement; groups: Group[]; rows: UseQueryResult<Frame[]>; bookmarks: Bookmark[] | undefined; sort: TraceSort; onSort: (by: TraceColumn) => void; find: string; found: Frame | null; onStep: (row: Frame, back: boolean) => void; onMenu: (row: Frame, other: Frame | null, e: MouseEvent) => void }) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [selected, setSelected] = useState<string | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const list = useMemo(() => sortRows(rows.data ?? [], sort), [rows.data, sort])

  // The frame that was found is there as soon as the rows of its time are.
  const shown = useRef<Frame | null>(null)
  useEffect(() => {
    const at = found ? list.findIndex((r) => r.frame === found.frame) : -1
    if (at < 0 || shown.current === found) return
    shown.current = found
    setSelected(rowOf(found!))
    const item = body.current?.querySelectorAll('.trace-item')[at]
    item?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    if (item) revealBytes(body.current!, item)
  }, [found, list])

  function toggle(row: Frame) {
    if (!canExpand(row)) return
    setOpen((old) => {
      const next = new Set(old)
      if (!next.delete(rowOf(row))) next.add(rowOf(row))
      return next
    })
  }
  function onKey(e: KeyboardEvent) {
    const index = list.findIndex((r) => rowOf(r) === selected)
    if (index < 0) return
    if (e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) onStep(list[index]!, e.key === 'ArrowUp')
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const to = index + (e.key === 'ArrowDown' ? 1 : -1)
      if (list[to]) {
        setSelected(rowOf(list[to]))
        body.current?.querySelectorAll('.trace-item')[to]?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      }
    } else if (e.key === 'Enter' || e.key === ' ') toggle(list[index]!)
    else return
    e.preventDefault()
  }

  return (
    <div className="trace-body" ref={body} role="grid" aria-rowcount={list.length} tabIndex={0} onKeyDown={onKey}>
      <TraceSheet groups={groups} bytes={Math.max(0, ...list.map((r) => byteCount(r.data)))} names={Math.max(0, ...list.map(nameLength))} fixed sort={sort} onSort={onSort}>
        {list.map((row) => {
          const key = rowOf(row)
          const expanded = open.has(key) && canExpand(row)
          const marks = marksOf(row, bookmarks)
          return (
            <div key={key} className="trace-item">
              <TraceRow row={row} fixed previous={row.previous} find={find} selected={key === selected} expanded={expanded} marks={marks} mine={m.mine} onMark={() => openMark(row, marks.here, m.mine)}
                onSelect={() => setSelected(key)} onMenu={(e) => onMenu(row, list.find((r) => rowOf(r) === selected) ?? null, e)} onToggle={() => toggle(row)} />
              {expanded && <FrameDetails m={m} row={row} previous={row.previous} find={find} groups={groups} />}
            </div>
          )
        })}
      </TraceSheet>
      {!rows.data && !rows.error && <Spinner label="Reading" />}
      {rows.data && !list.length && <p className="empty">No frame up to this time matches.</p>}
    </div>
  )
}
