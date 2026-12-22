import { useVirtualizer } from '@tanstack/react-virtual'
import { type ReactNode, useEffect, useRef } from 'react'

export interface Column { title: string; width: string; right?: boolean; hint?: string }

interface Props {
  label: string
  columns: Column[]
  count: number
  cells: (row: number) => ReactNode[]
  pick: (row: number) => void
  selected?: number | null
  stale?: boolean
}

/** A long table that only renders the visible rows. Every row is a button. */
export function RowList({ label, columns, count, cells, pick, selected = null, stale }: Props) {
  const body = useRef<HTMLDivElement>(null)
  const virtual = useVirtualizer({ count, getScrollElement: () => body.current, estimateSize: () => 26, scrollPaddingStart: 26, overscan: 10 })
  const style = { gridTemplateColumns: columns.map((c) => c.width).join(' ') }
  useEffect(() => { if (selected !== null && selected < count) virtual.scrollToIndex(selected) }, [selected])

  return (
    <div className={`row-list ${stale ? 'stale' : ''}`} ref={body} role="table" aria-label={label} aria-rowcount={count}>
      <div className="row-head" role="row" style={style}>
        {columns.map((c) => <span key={c.title} role="columnheader" className={c.right ? 'right' : ''} title={c.hint}>{c.title}</span>)}
      </div>
      <div style={{ height: virtual.getTotalSize(), position: 'relative' }}>
        {virtual.getVirtualItems().map(({ index, start }) => (
          <button key={index} type="button" role="row" className={`row ${index === selected ? 'active' : ''}`} style={{ ...style, transform: `translateY(${start}px)` }} onClick={() => pick(index)}>
            {cells(index).map((cell, i) => <span key={i} role="cell" className={columns[i]!.right ? 'right' : ''}>{cell}</span>)}
          </button>
        ))}
      </div>
    </div>
  )
}
