import { useVirtualizer } from '@tanstack/react-virtual'
import { type CSSProperties, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode, useEffect, useRef } from 'react'
import { Icon } from '../../shared/ui'
import type { Sorting } from './sorting'
import type { Resizing } from './widths'

export interface Column { title: string; width: string; right?: boolean; hint?: string }

/** The width of a table whose columns do not all fit, so that every row has the same one. */
export const sheet = (columns: Column[]) => ({ '--sheet': `${columns.reduce((sum, c) => sum + parseFloat(/[\d.]+px/.exec(c.width)![0]) + 14, 10)}px` }) as CSSProperties

export const gridOf = (columns: Column[]) => ({ gridTemplateColumns: columns.map((c) => c.width).join(' ') })

interface Props {
  label: string
  columns: Column[]
  count: number
  cells: (row: number) => ReactNode[]
  pick: (row: number, e: MouseEvent) => void
  open?: (row: number) => void // double-click
  action?: (row: number) => ReactNode // a button in the first column, whose cell stays empty
  selected?: number | null | ((row: number) => boolean) // a function when there can be several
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
  const style = gridOf(columns)
  useEffect(() => { if (typeof selected === 'number' && selected < count) virtual.scrollToIndex(selected) }, [typeof selected === 'number' && selected])

  return (
    <div className={`row-list ${stale ? 'stale' : ''} ${wide ? 'wide' : ''} ${resizing ? 'resizable' : ''}`} style={wide ? sheet(columns) : undefined} ref={body} role="table" aria-label={label} aria-rowcount={count}>
      <ListHead columns={columns} sorting={sorting} resizing={resizing} onMenu={onHeadMenu} />
      <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
        {virtual.getVirtualItems().map(({ index, start }) => (
          <div key={index} className="row-place" style={{ transform: `translateY(${start}px)` }}>
            <button type="button" role="row" className={`row ${(typeof selected === 'function' ? selected(index) : index === selected) ? 'active' : ''}`} style={style} onClick={(e) => pick(index, e)} onDoubleClick={open && (() => open(index))}>
              {cells(index).map((cell, i) => <span key={i} role="cell" className={columns[i]!.right ? 'right' : ''}>{cell}</span>)}
            </button>
            {action && <div className="row-action">{action(index)}</div>}
          </div>
        ))}
      </div>
    </div>
  )
}

export function ListHead({ columns, sorting, resizing, onMenu }: { columns: Column[]; sorting?: Sorting; resizing?: Resizing; onMenu?: (e: MouseEvent) => void }) {
  return (
    <div className="row-head" role="row" style={gridOf(columns)} onContextMenu={onMenu}>
      {columns.map((c, i) => {
        const on = sorting?.by?.by === i ? sorting.by : null
        return (
          <span key={c.title} role="columnheader" className={c.right ? 'right' : ''} title={c.hint} aria-sort={on ? (on.down ? 'descending' : 'ascending') : undefined}>
            {sorting?.can(i) ? <button type="button" className="sort" title={[c.hint, 'Click to sort'].filter(Boolean).join('.\n')} onClick={() => sorting.click(i)}>{c.title}{on && <Icon name={on.down ? 'down' : 'up'} size={11} />}</button> : resizing ? <span>{c.title}</span> : c.title}
            {resizing && <Border name={c.title || 'the buttons'} at={i} resizing={resizing} />}
          </span>
        )
      })}
    </div>
  )
}

const STEP = 10

/**
 * The right border of a column in the header: drag it, or double-click it to fit the rows that can be seen.
 * `rows`: the grids below the header that have the same columns. `before`: what these have before the first column.
 */
export function Border({ name, at, resizing: { drag, done }, rows = '.row', before = 0 }: { name: string; at: number; resizing: Resizing; rows?: string; before?: number }) {
  const from = useRef<{ x: number; now: number[] } | null>(null)
  const measure = (e: { currentTarget: HTMLElement }) => getComputedStyle(e.currentTarget.parentElement!.parentElement!).gridTemplateColumns.split(' ').slice(before).map(parseFloat)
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
    const range = e.currentTarget.ownerDocument.createRange()
    const table = e.currentTarget.closest('[role=table], [role=grid]')!
    const cells = [e.currentTarget.parentElement!.firstElementChild!, ...table.querySelectorAll(`${rows} > :nth-child(${before + at + 1})`)]
    const wanted = Math.max(...cells.map((cell) => {
      range.selectNodeContents(cell)
      return range.getBoundingClientRect().width
    }))
    const { paddingLeft, paddingRight } = getComputedStyle(e.currentTarget.parentElement!)
    drag(measure(e), at, Math.ceil(wanted + parseFloat(paddingLeft) + parseFloat(paddingRight)) + 4)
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
