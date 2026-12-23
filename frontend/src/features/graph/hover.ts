import { create } from 'zustand'
import { type ProbeName, useWorkspace } from '../workspace/store'

/** Time, and position on the screen. With `probe`, the pointer is on that probe or holds it. */
export interface Pointer { t: number; x: number; y: number; probe?: ProbeName }

interface Hover {
  at: Pointer | null
  id: string | null // the one signal the pointer is on, in the plot or in the legend
}

/** Separate from the workspace, because it changes all the time. */
export const useHover = create<Hover>()(() => ({ at: null, id: null }))

export interface Touch { name: ProbeName; x: number; y: number; held: boolean }
/** The curves of every lane. The probes lie above them, so they pass on where the pointer is. */
export const touchCurves = new Map<string, (touch: Touch | null) => void>()

/**
 * Reads the curve at which the pointer touches a probe. `x` is the probe, not the pointer that may be ahead of it.
 * As in CANape, a held probe in single-signal mode only reads the active signal, wherever the pointer is.
 */
export function touchProbe(touch: Touch | null) {
  const { single, active, panes } = useWorkspace.getState()
  const own = touch?.held && single && panes.find((p) => p.signals.includes(active!))?.id
  const lane = own || touch && document.elementsFromPoint(touch.x, touch.y).find((e) => e.matches('.lane-plot'))?.closest<HTMLElement>('.lane')?.dataset.pane
  useHover.setState({ at: null, id: null })
  touchCurves.forEach((read, pane) => read(pane === lane ? touch : null))
}
