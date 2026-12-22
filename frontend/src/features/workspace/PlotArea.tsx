import { useQueryClient } from '@tanstack/react-query'
import { type DragEvent, useEffect, useRef, useState } from 'react'
import type { Group } from '../../api/types'
import { PlotPane } from './PlotPane'
import { useWorkspace } from './store'

export const DRAG_TYPE = 'application/x-meas-signal'

export function PlotArea({ measurementId, canLog }: { measurementId: string; canLog: boolean }) {
  const { panes, signals } = useWorkspace()
  const { add, move, stack, overlay } = useWorkspace.getState()
  const client = useQueryClient()
  const body = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [target, setTarget] = useState<string | null>(null)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry!.contentRect
      setSize({ width: Math.floor(width), height: Math.floor(height) })
    })
    observer.observe(body.current!)
    return () => observer.disconnect()
  }, [])

  function onDrop(e: DragEvent, paneId: string | null) {
    const id = e.dataTransfer.getData(DRAG_TYPE)
    setTarget(null)
    if (!id) return
    e.preventDefault()
    e.stopPropagation()
    if (signals[id]) return move(id, paneId)
    const groups = client.getQueryData<Group[]>(['channels', measurementId]) ?? []
    for (const group of groups) {
      const signal = group.signals.find((s) => s.id === id)
      if (signal) return add(signal, group, paneId ?? undefined)
    }
  }
  const dropTarget = (paneId: string | null) => ({
    onDragOver: (e: DragEvent) => {
      if (!e.dataTransfer.types.includes(DRAG_TYPE)) return
      e.preventDefault()
      e.stopPropagation()
      setTarget(paneId ?? 'new')
    },
    onDragLeave: () => setTarget(null),
    onDrop: (e: DragEvent) => onDrop(e, paneId),
  })

  // Every chart reserves the same width for Y axes, so all time axes line up.
  const scales = panes.map((p) => new Set(p.signals.filter((id) => signals[id]!.visible).map((id) => scaleKey(signals[id]!))).size)
  const axes = Math.max(1, ...scales)
  const height = Math.max(110, Math.floor((size.height - 4) / Math.max(panes.length, 1)))

  return (
    <section className="plot-area" aria-label="Charts">
      {panes.length > 0 && (
        <div className="plot-tools">
          <button type="button" onClick={stack}>One chart per signal</button>
          <button type="button" onClick={overlay}>All in one chart</button>
          <span className="muted small">Drag to zoom · wheel to zoom · Shift+drag to move · double-click to fit</span>
        </div>
      )}
      <div className={`plot-body ${target === 'new' ? 'drop' : ''}`} ref={body} {...dropTarget(null)}>
        {panes.length === 0 && (
          <div className="empty">
            <p><strong>Choose a signal on the left to draw it here</strong></p>
            <p className="muted">
              {canLog ? 'CAN signals appear after a DBC file is attached.' : 'Drag a second signal onto a chart to compare them in one chart.'}
            </p>
          </div>
        )}
        {size.width > 0 && panes.map((pane, i) => (
          <div key={pane.id} className={target === pane.id ? 'drop' : ''} {...dropTarget(pane.id)}>
            <PlotPane measurementId={measurementId} pane={pane} width={size.width} height={height} axes={axes} first={i === 0} last={i === panes.length - 1} />
          </div>
        ))}
      </div>
    </section>
  )
}

/** Signals with the same unit share a Y axis. States always get their own. */
export function scaleKey(s: { id: string; unit: string; discrete: boolean; value_table: unknown }): string {
  return s.value_table || (s.discrete && !s.unit) ? `state:${s.id}` : `unit:${s.unit}`
}
