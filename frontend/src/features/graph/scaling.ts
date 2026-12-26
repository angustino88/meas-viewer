import { drawn } from '../workspace/data'
import { clampRange, lockedIn, type Range, type Scaling, useWorkspace, yKey } from '../workspace/store'
import { around, together } from '../workspace/where'
import { currentY, scaleKey } from './scales'

/**
 * The scaling commands. As in CANape, two modes decide what they change: the axis mode
 * (time, Y, or both) and the signal mode (the selected signals, or all).
 */
type State = ReturnType<typeof useWorkspace.getState>

const usesX = (s: State) => s.axisMode !== 'y'
const usesY = (s: State) => s.axisMode !== 'x'

/** Signals of a lane that are drawn at the moment. */
export function drawnIn(s: Pick<State, 'signals' | 'selected' | 'show' | 'panes' | 'most'>, ids: string[]): string[] {
  const only = s.show === 'only' && s.selected.length > 0
  const locked = lockedIn(s)
  return ids.filter((id) => s.signals[id]!.visible && !locked.has(id) && (!only || s.selected.includes(id)))
}

/** The Y axes in use, each once, with the current signal mode. */
function axesInUse(s: State, single = s.single): string[] {
  return [...new Set(s.panes.flatMap((p) =>
    drawnIn(s, p.signals)
      .filter((id) => !single || s.selected.includes(id))
      .map((id) => yKey(p.id, scaleKey({ ...s.signals[id]!, ...drawn.get(id) }, s.bands[p.id]))),
  ))]
}

function changeY(s: State, keys: string[], range: (min: number, max: number) => [number, number]): Pick<Scaling, 'yRanges'> {
  const yRanges = { ...s.yRanges }
  for (const key of keys) {
    const now = currentY.get(key) // unknown for a lane that is far outside the visible part
    if (now) yRanges[key] = range(...now)
  }
  return { yRanges }
}

/** E and D: around the middle of the view. */
export function zoom(factor: number) {
  const s = useWorkspace.getState()
  const { start, end } = s.view!
  const half = ((end - start) / 2) * factor
  s.rescale({
    ...(usesX(s) && { view: { start: (start + end) / 2 - half, end: (start + end) / 2 + half } }),
    ...(usesY(s) && changeY(s, axesInUse(s), (min, max) => {
      const middle = (min + max) / 2
      return [middle - ((max - min) / 2) * factor, middle + ((max - min) / 2) * factor]
    })),
  })
}

export function fit() {
  const s = useWorkspace.getState()
  s.rescale({ ...(usesX(s) && { view: s.full }), ...(usesY(s) && automatic(s)) })
}

/** The time with data of the selected signals, or of all when none is selected. null: they have none, or it is not read yet. */
export function dataTime(s: Pick<State, 'panes' | 'most' | 'signals' | 'selected' | 'show' | 'spans'>): Range | null {
  const ids = s.panes.flatMap((p) => drawnIn(s, p.signals))
  const chosen = ids.filter((id) => s.selected.includes(id))
  return together((chosen.length ? chosen : ids).flatMap((id) => s.spans[id] ?? []))
}

/** Shift+G: to the part of the recording where these signals have data. */
export function goToData() {
  const s = useWorkspace.getState()
  const time = dataTime(s)
  if (time) s.rescale({ view: around(time) })
}

/** The time between the probes, with a little room so that both stay visible. null: they are not both on, or at one place. */
export function betweenProbes({ probes, probeCount }: Pick<State, 'probes' | 'probeCount'>): Range | null {
  if (!probes || probeCount < 2 || probes.p1 === probes.p2) return null
  const [a, b] = [Math.min(probes.p1, probes.p2), Math.max(probes.p1, probes.p2)]
  return { start: a - (b - a) * 0.05, end: b + (b - a) * 0.05 }
}

/** Shift+F: as fit, but only for the time between the probes. */
export function fitBetweenProbes() {
  const s = useWorkspace.getState()
  const view = betweenProbes(s)
  if (view) s.rescale({ ...(usesX(s) && { view }), ...(usesY(s) && automatic(s)) })
}

/** Automatic Y axes, and no stacking, for the signals of the current mode. */
function automatic(s: State): Pick<Scaling, 'yRanges' | 'bands'> {
  if (!s.single) return { yRanges: {}, bands: {} }
  const keys = axesInUse(s)
  return {
    yRanges: Object.fromEntries(Object.entries(s.yRanges).filter(([key]) => !keys.includes(key))),
    bands: Object.fromEntries(Object.entries(s.bands).map(([pane, ids]) => [pane, ids.filter((id) => !s.selected.includes(id))])),
  }
}

/** B: every signal gets its own part of the lane, so that none covers another one. */
export function stackSignals() {
  const s = useWorkspace.getState()
  const bands = { ...s.bands }
  for (const p of s.panes) {
    const ids = drawnIn(s, p.signals).filter((id) => !s.single || s.selected.includes(id))
    if (ids.length > 1) bands[p.id] = ids
  }
  const { yRanges } = automatic(s)
  s.rescale({ bands, yRanges })
}

export function saveHome() {
  const { view, yRanges, bands } = useWorkspace.getState()
  useWorkspace.setState({ home: { view, yRanges, bands } })
}

export function goHome() {
  const s = useWorkspace.getState()
  const { view, yRanges, bands } = s.home ?? { view: s.full, yRanges: {}, bands: {} }
  s.rescale({ ...(usesX(s) && { view }), ...(usesY(s) && { yRanges, bands }) })
}

/** Moves the curves by a part of the lane, or by pixels. Positive is up. */
export function moveCurves(part: number, everything = false) {
  const s = useWorkspace.getState()
  s.rescale(changeY(s, axesInUse(s, everything ? false : s.single), (min, max) => {
    const shift = (max - min) * part
    return [min - shift, max - shift]
  }))
}

/** R: axis limits without decimals. */
export function roundAxes() {
  const s = useWorkspace.getState()
  s.rescale(changeY(s, axesInUse(s), (min, max) => [Math.floor(min), Math.ceil(max)]))
}

/** The wheel over a lane in Y mode. `at` is the height of the pointer, 0 is the top. */
export function zoomLane(paneId: string, factor: number, at: number) {
  const s = useWorkspace.getState()
  const keys = axesInUse(s).filter((key) => key.startsWith(yKey(paneId, '')))
  s.adjust(changeY(s, keys, (min, max) => {
    const pivot = max - at * (max - min)
    return [pivot - (pivot - min) * factor, pivot + (max - pivot) * factor]
  }))
}

/** Takes hold of a lane. The result moves the view by parts of the width and the height from there. null: not in this direction. */
export function grab(paneId: string) {
  const s = useWorkspace.getState()
  const { view, yRanges } = s
  const axes = axesInUse(s).filter((key) => key.startsWith(yKey(paneId, ''))).flatMap((key) => (currentY.has(key) ? [[key, currentY.get(key)!] as const] : []))
  return (right: number | null, down: number | null) => {
    const { full, adjust } = useWorkspace.getState()
    if (!view || !full) return
    const shift = (view.end - view.start) * (right ?? 0)
    adjust({
      ...(right !== null && { view: clampRange({ start: view.start - shift, end: view.end - shift }, full) }),
      ...(down !== null && { yRanges: { ...yRanges, ...Object.fromEntries(axes.map(([key, [min, max]]) => [key, [min + (max - min) * down, max + (max - min) * down] as [number, number]])) } }),
    })
  }
}

/** A rectangle drawn with the mouse. Heights are parts of the lane, 0 is the top. */
export function zoomTo(paneId: string, view: Scaling['view'], heights: [number, number] | null) {
  const s = useWorkspace.getState()
  const keys = heights ? axesInUse(s).filter((key) => key.startsWith(yKey(paneId, ''))) : []
  s.rescale({
    ...(view && { view }),
    ...(keys.length > 0 && changeY(s, keys, (min, max) => [max - heights![1] * (max - min), max - heights![0] * (max - min)])),
  })
}
