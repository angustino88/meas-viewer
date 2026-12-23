import type { UseQueryResult } from '@tanstack/react-query'
import { type KeyboardEvent, useMemo, useRef, useState } from 'react'
import type { Frame, Group, LatestFrame, Measurement, TraceColumn, TraceSort } from '../../api/types'
import { Spinner } from '../../shared/ui'
import { byteCount } from './bytes'
import { sortRows } from './sort'
import { canExpand, FrameDetails, TraceRow, TraceSheet } from './TraceRow'

/** What a row stands for. The frame in it changes with the time. */
const keyOf = (r: Frame) => [r.channel, r.can_id, r.extended, r.rx, r.error].join('/')

/** One row per identifier, always at the same place, with its last frame at one time. */
export function FixedTrace({ m, groups, rows, sort, onSort }: { m: Measurement; groups: Group[]; rows: UseQueryResult<LatestFrame[]>; sort: TraceSort; onSort: (by: TraceColumn) => void }) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [selected, setSelected] = useState<string | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const list = useMemo(() => sortRows(rows.data ?? [], sort), [rows.data, sort])

  function toggle(row: Frame) {
    if (!canExpand(row)) return
    setOpen((old) => {
      const next = new Set(old)
      if (!next.delete(keyOf(row))) next.add(keyOf(row))
      return next
    })
  }
  function onKey(e: KeyboardEvent) {
    const index = list.findIndex((r) => keyOf(r) === selected)
    if (index < 0) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const to = index + (e.key === 'ArrowDown' ? 1 : -1)
      if (list[to]) {
        setSelected(keyOf(list[to]))
        body.current?.querySelectorAll('.trace-item')[to]?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      }
    } else if (e.key === 'Enter' || e.key === ' ') toggle(list[index]!)
    else return
    e.preventDefault()
  }

  return (
    <div className="trace-body" ref={body} role="grid" aria-rowcount={list.length} tabIndex={0} onKeyDown={onKey}>
      <TraceSheet groups={groups} bytes={Math.max(0, ...list.map((r) => byteCount(r.data)))} fixed sort={sort} onSort={onSort}>
        {list.map((row) => {
          const key = keyOf(row)
          const expanded = open.has(key) && canExpand(row)
          return (
            <div key={key} className="trace-item">
              <TraceRow row={row} fixed previous={row.previous} selected={key === selected} expanded={expanded}
                onSelect={() => setSelected(key)} onToggle={() => toggle(row)} />
              {expanded && <FrameDetails m={m} row={row} previous={row.previous} groups={groups} />}
            </div>
          )
        })}
      </TraceSheet>
      {!rows.data && !rows.error && <Spinner label="Reading" />}
      {rows.data && !list.length && <p className="empty">No frame up to this time matches.</p>}
    </div>
  )
}
