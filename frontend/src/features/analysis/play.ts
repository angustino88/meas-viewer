import { create } from 'zustand'
import { clampRange, type ProbeName, type Range, useWorkspace } from '../workspace/store'

export const SPEEDS = [0.1, 0.25, 0.5, 1, 2, 5, 10]
export const STEPS = [0.1, 0.5, 1, 2, 5, 10, 30, 60] // s
const LONGEST = 250 // ms. In a hidden tab no pictures are drawn, and P1 must not jump afterwards

/** P1 moves by itself, as fast as it was recorded or at another speed. */
export const usePlay = create<{ playing: boolean; speed: number; step: number | null }>()(() => ({ playing: false, speed: 1, step: null }))

let until: number | null = null // null: to the end of the recording

let frame = 0
let last = 0
let mine = NaN // where P1 was put. Elsewhere: someone else has moved it

export function stopPlay() {
  if (!usePlay.getState().playing) return
  cancelAnimationFrame(frame)
  usePlay.setState({ playing: false })
  const { probes, setProbe } = useWorkspace.getState()
  if (probes?.p1 === mine) setProbe('p1', mine) // no longer dragged: the exact values are read now
}

function put(t: number) {
  useWorkspace.getState().setProbe('p1', Math.round(t), true)
  const s = useWorkspace.getState()
  mine = s.probes!.p1
  if (!s.view || (mine >= s.view.start && mine <= s.view.end)) return
  // A new page is easier to follow than many small moves, and shows what comes next.
  const span = s.view.end - s.view.start
  useWorkspace.setState({ view: clampRange({ start: mine - span * 0.1, end: mine + span * 0.9 }, s.full!), seeking: false })
}

function step(now: number) {
  const { probes, full, probeCount } = useWorkspace.getState()
  if (!full || !probeCount || probes?.p1 !== mine) return stopPlay()
  const end = until ?? full.end
  put(Math.min(mine + Math.min(now - last, LONGEST) * 1e6 * usePlay.getState().speed, end))
  last = now
  if (mine >= end) return stopPlay()
  frame = requestAnimationFrame(step)
}

/** With `end` only up to there, otherwise to the end of the recording. */
export function startPlay(end: number | null = null) {
  const { probes, full } = useWorkspace.getState()
  if (!full || usePlay.getState().playing) return
  until = end
  put(probes && probes.p1 < full.end ? probes.p1 : full.start)
  usePlay.setState({ playing: true })
  last = performance.now()
  frame = requestAnimationFrame(step)
}

export const togglePlay = () => (usePlay.getState().playing ? stopPlay() : startPlay())

/**
 * The step in seconds when none is chosen: about a 50th of the visible time, as 1, 2 or 5 times a power of ten.
 * So zooming in gives finer steps.
 */
export function autoStep(view: Range | null): number {
  const wanted = Math.max(view ? (view.end - view.start) / 50e9 : 1, 0.01)
  const power = 10 ** Math.floor(Math.log10(wanted))
  const digit = [5, 2, 1].find((d) => d * power <= wanted) ?? 1
  return Number((digit * power).toPrecision(1))
}

/** Moves P1 one step back or on, or the other probe when a picture shows that one. */
export function stepPlay(direction: -1 | 1, probe: ProbeName = 'p1') {
  stopPlay()
  const s = useWorkspace.getState()
  if (!s.probes) return
  s.setProbe(probe, s.probes[probe] + direction * (usePlay.getState().step ?? autoStep(s.view)) * 1e9)
  useWorkspace.getState().showProbe()
}
