import type { LivePointer } from '../../api/types'
import { useHover } from '../graph/hover'
import { useWorkspace } from '../workspace/store'

/** Where the mouse is in the graph or in its legend. */
export function pointerNow(): LivePointer | null {
  const { at, id } = useHover.getState()
  if (!at) return id === null ? null : { t: null, y: null, lane: id, signal: id, row: null }
  const plot = document.elementsFromPoint(at.x, at.y).find((e) => e.matches('.lane-plot'))
  const pane = useWorkspace.getState().panes.find((p) => p.id === plot?.closest<HTMLElement>('.lane')?.dataset.pane)
  const box = plot?.getBoundingClientRect()
  return {
    t: Math.round(at.t),
    y: box && pane ? Math.round(Math.min(Math.max((at.y - box.top) / box.height, 0), 1) * 1000) / 1000 : null,
    lane: pane?.signals[0] ?? null,
    signal: id,
    row: null,
  }
}
