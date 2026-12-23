import { create } from 'zustand'
import { useWorkspace } from '../workspace/store'

export const SPEEDS = [0.1, 0.25, 0.5, 1, 2, 5, 10]
const LONGEST = 250 // ms. In a hidden tab no pictures are drawn, and P1 must not jump afterwards

/** P1 moves by itself, as fast as it was recorded or at another speed. */
export const usePlay = create<{ playing: boolean; speed: number }>()(() => ({ playing: false, speed: 1 }))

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
  s.showProbe()
  mine = s.probes!.p1
}

function step(now: number) {
  const { probes, full, probeCount } = useWorkspace.getState()
  if (!full || !probeCount || probes?.p1 !== mine) return stopPlay()
  put(mine + Math.min(now - last, LONGEST) * 1e6 * usePlay.getState().speed)
  last = now
  if (mine >= full.end) return stopPlay()
  frame = requestAnimationFrame(step)
}

export function startPlay() {
  const { probes, full } = useWorkspace.getState()
  if (!full || usePlay.getState().playing) return
  put(probes && probes.p1 < full.end ? probes.p1 : full.start)
  usePlay.setState({ playing: true })
  last = performance.now()
  frame = requestAnimationFrame(step)
}

export const togglePlay = () => (usePlay.getState().playing ? stopPlay() : startPlay())

/** Moves P1 by a short time, to look at a moment in detail. */
export function stepPlay(seconds: number) {
  stopPlay()
  const s = useWorkspace.getState()
  if (!s.probes) return
  s.setProbe('p1', s.probes.p1 + seconds * 1e9)
  useWorkspace.getState().showProbe()
}
