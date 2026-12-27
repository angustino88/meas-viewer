import { useVirtualizer } from '@tanstack/react-virtual'
import { type CSSProperties, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode, useEffect, useRef } from 'react'
import { Icon } from '../../shared/ui'
import type { Sorting } from './sorting'
import type { Resizing } from './widths'

export interface Column { title: string; width: string; right?: boolean; hint?: string; begins?: boolean /* a group of columns: there is a line before it */ }

/** The width of a table whose columns do not all fit, so that every row has the same one. */
export const sheet = (columns: Column[]) => ({ '--sheet': `${columns.reduce((sum, c) => sum + parseFloat(/[\d.]+px/.exec(c.width)![0]) + 14, 10)}px` }) as CSSProperties

interface Props {
  label: string
  columns: Column[]
  count: number
  cells: (row: number) => ReactNode[]
  pick: (row: number) => void
  open?: (row: number) => void // double-click
  action?: (row: number) => ReactNode // a button in the first column, whose cell stays empty
  selected?: number | null
  stale?: boolean
  sorting?: Sorting
  wide?: boolean // it can be scrolled sideways when the columns do not fit
  resizing?: Resizing // the user can drag the borders of the columns
  onHeadMenu?: (e: MouseEvent) => void // right-click on the header
}

/** A long table that only renders the visible rows. Every row is a button. */
export function RowList({ label, columns, count, cells, pick, open, action, selected = null, stale, sorting, wide, resizing, onHeadMenu }: Props) {
  const body = useRef<HTMLDivElement>(null)
  const virtual = useVirtualizer({ count, getScrollElement: () => body.current, estimateSize: () => 26, scrollPaddingStart: 26, overscan: 10 })
  const style = { gridTemplateColumns: columns.map((c) => c.width).join(' ') }
  useEffect(() => { if (selected !== null && selected < count) virtual.scrollToIndex(selected) }, [selected])

  return (
    <div className={`row-list ${stale ? 'stale' : ''} ${wide ? 'wide' : ''} ${resizing ? 'resizable' : ''}`} style={wide ? sheet(columns) : undefined} ref={body} role="table" aria-label={label} aria-rowcount={count}>
      <div className="row-head" role="row" style={style} onContextMenu={onHeadMenu}>
        {columns.map((c, i) => {
          const on = sorting?.by?.by === i ? sorting.by : null
          return (
            <span key={c.title} role="columnheader" className={look(c)} title={c.hint} aria-sort={on ? (on.down ? 'descending' : 'ascending') : undefined}>
              {sorting?.can(i) ? <button type="button" className="sort" title={[c.hint, 'Click to sort'].filter(Boolean).join('.\n')} onClick={() => sorting.click(i)}>{c.title}{on && <Icon name={on.down ? 'down' : 'up'} size={11} />}</button> : resizing ? <span>{c.title}</span> : c.title}
              {resizing && <Border name={c.title} at={i} resizing={resizing} />}
            </span>
          )
        })}
      </div>
      <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
        {virtual.getVirtualItems().map(({ index, start }) => (
          <div key={index} className="row-place" style={{ transform: `translateY(${start}px)` }}>
            <button type="button" role="row" className={`row ${index === selected ? 'active' : ''}`} style={style} onClick={() => pick(index)} onDoubleClick={open && (() => open(index))}>
              {cells(index).map((cell, i) => <span key={i} role="cell" className={look(columns[i]!)}>{cell}</span>)}
            </button>
            {action && <div className="row-action">{action(index)}</div>}
          </div>
        ))}
      </div>
    </div>
  )
}

const look = ({ right, begins }: Column) => `${right ? 'right' : ''} ${begins ? 'begins' : ''}`.trim()
const STEP = 10

/** The right border of a column in the header: drag it, or double-click it to fit the rows that can be seen. */
function Border({ name, at, resizing: { drag, done } }: { name: string; at: number; resizing: Resizing }) {
  const from = useRef<{ x: number; now: number[] } | null>(null)
  const measure = (e: { currentTarget: HTMLElement }) => getComputedStyle(e.currentTarget.closest('.row-head')!).gridTemplateColumns.split(' ').map(parseFloat)
  function start(e: PointerEvent<HTMLElement>) {
    if (e.button) return
    e.preventDefault() // it would select text
    e.currentTarget.setPointerCapture(e.pointerId)
    from.current = { x: e.clientX, now: measure(e) }
  }
  function move(e: PointerEvent) {
    if (from.current && e.clientX !== from.current.x) drag(from.current.now, at, from.current.now[at]! + e.clientX - from.current.x)
  }
  function end() {
    if (from.current) done()
    from.current = null
  }
  function fit(e: { currentTarget: HTMLElement }) {
    const range = document.createRange()
    const cells = e.currentTarget.closest('.row-list')!.querySelectorAll(`.row > :nth-child(${at + 1}), .row-head > :nth-child(${at + 1}) > :first-child`)
    const wanted = Math.max(...[...cells].map((cell) => {
      range.selectNodeContents(cell)
      return range.getBoundingClientRect().width
    }))
    drag(measure(e), at, Math.ceil(wanted) + 4)
    done()
  }
  function onKey(e: KeyboardEvent<HTMLElement>) {
    const step = { ArrowLeft: -STEP, ArrowRight: STEP }[e.key]
    if (e.key === 'Enter') fit(e)
    else if (step) { const now = measure(e); drag(now, at, now[at]! + step); done() }
    else return
    e.preventDefault()
    e.stopPropagation() // the arrows also move the probe
  }
  return (
    <i className="column-border" role="separator" aria-orientation="vertical" aria-label={`Width of ${name}`} tabIndex={0} title="Drag to change the width. Double-click to fit the text"
      onPointerDown={start} onPointerMove={move} onPointerUp={end} onPointerCancel={end} onDoubleClick={fit} onKeyDown={onKey} />
  )
}
