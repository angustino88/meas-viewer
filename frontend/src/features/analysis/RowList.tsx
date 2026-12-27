import { useVirtualizer } from '@tanstack/react-virtual'
import { type CSSProperties, type MouseEvent, type ReactNode, useEffect, useRef } from 'react'
import { Icon } from '../../shared/ui'
import type { Sorting } from './sorting'

export interface Column { title: string; width: string; right?: boolean; hint?: string }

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
  onHeadMenu?: (e: MouseEvent) => void // right-click on the header
}

/** A long table that only renders the visible rows. Every row is a button. */
export function RowList({ label, columns, count, cells, pick, open, action, selected = null, stale, sorting, wide, onHeadMenu }: Props) {
  const body = useRef<HTMLDivElement>(null)
  const virtual = useVirtualizer({ count, getScrollElement: () => body.current, estimateSize: () => 26, scrollPaddingStart: 26, overscan: 10 })
  const style = { gridTemplateColumns: columns.map((c) => c.width).join(' ') }
  useEffect(() => { if (selected !== null && selected < count) virtual.scrollToIndex(selected) }, [selected])

  return (
    <div className={`row-list ${stale ? 'stale' : ''} ${wide ? 'wide' : ''}`} style={wide ? sheet(columns) : undefined} ref={body} role="table" aria-label={label} aria-rowcount={count}>
      <div className="row-head" role="row" style={style} onContextMenu={onHeadMenu}>
        {columns.map((c, i) => {
          const on = sorting?.by?.by === i ? sorting.by : null
          return (
            <span key={c.title} role="columnheader" className={c.right ? 'right' : ''} title={c.hint} aria-sort={on ? (on.down ? 'descending' : 'ascending') : undefined}>
              {sorting?.can(i) ? <button type="button" className="sort" title={[c.hint, 'Click to sort'].filter(Boolean).join('.\n')} onClick={() => sorting.click(i)}>{c.title}{on && <Icon name={on.down ? 'down' : 'up'} size={11} />}</button> : c.title}
            </span>
          )
        })}
      </div>
      <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
        {virtual.getVirtualItems().map(({ index, start }) => (
          <div key={index} className="row-place" style={{ transform: `translateY(${start}px)` }}>
            <button type="button" role="row" className={`row ${index === selected ? 'active' : ''}`} style={style} onClick={() => pick(index)} onDoubleClick={open && (() => open(index))}>
              {cells(index).map((cell, i) => <span key={i} role="cell" className={columns[i]!.right ? 'right' : ''}>{cell}</span>)}
            </button>
            {action && <div className="row-action">{action(index)}</div>}
          </div>
        ))}
      </div>
    </div>
  )
}
