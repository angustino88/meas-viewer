import type { Group } from '../../api/types'
import { resetEvents } from '../analysis/events'
import { useHistogram, useSpectrum, useTable } from '../analysis/values'
import type { Chosen } from '../analysis/carParts'
import { useVehicle } from '../analysis/vehicle'
import { resetXy } from '../analysis/xy'
import { MOST_OPEN, type TracePlace, useTracePlace } from '../trace/state'
import { addRecording, comparedSources, findSignal, type SignalRef } from '../workspace/compare'
import { apply, capture, type Display, isObject, isRef, parseDisplay, type Session } from '../workspace/display'
import { applyPanels, capturePanels, type Panels, parsePanels } from '../workspace/panels'
import { clampRange, LETTERS, type Pane, type ProbeCount, type ProbeName, type Range, useWorkspace } from '../workspace/store'

/**
 * Everything that one window shows of a recording, for the others in a session. It is in parts, so that only what has
 * changed is changed there too: moving a probe must not draw all lanes again.
 */
export interface Look {
  compared: Omit<Session['compared'][number], 'filename'>[] // without the name: not everyone may be able to open it
  display: Display
  time: { view: Range | null; probes: Record<ProbeName, number> | null; probeCount: ProbeCount; activeProbe: ProbeName } // view null: everything
  chosen: { selected: (SignalRef & { recording?: string })[]; show: 'all' | 'color' | 'only' } // the active one is the last
  panels: Panels
  vehicle: Pick<ReturnType<typeof useVehicle.getState>, 'view' | 'whole' | 'camera3d' | 'hidden' | 'part' | 'apart' | 'through'>
  place: TracePlace // in the trace
  length: number | null // of the recording. Of an MF4 file, not everyone knows it from the beginning
}

export function lookNow(groups: Group[]): Look {
  const s = useWorkspace.getState()
  const panels = capturePanels(groups)
  delete panels.bus?.limit // everyone has an own one for all recordings
  const letters = new Map(s.compared.map((c) => [c.id, c.letter]))
  const sources = new Map([...groups, ...comparedSources().flatMap((x) => x.groups)].map((g) => [g.id, g.source]))
  const whole = !s.view || (s.view.start === s.full?.start && s.view.end === s.full.end)
  const ids = [...s.selected.filter((x) => x !== s.active), ...(s.active ? [s.active] : [])]
  const { view, whole: path, camera3d, hidden, part, apart, through } = useVehicle.getState()
  return {
    compared: s.compared.map(({ id, letter, offset }) => ({ id, letter, offset })),
    display: capture(s, groups),
    time: { view: whole ? null : s.view, probes: s.probes, probeCount: s.probeCount, activeProbe: s.activeProbe },
    chosen: {
      show: s.show,
      selected: ids.flatMap((id) => {
        const x = s.signals[id]
        const ref = x && { name: x.name, group: x.group, source: sources.get(x.groupId) ?? '' }
        return !ref ? [] : x.recording ? [{ ...ref, recording: letters.get(x.recording)! }] : [ref]
      }),
    },
    panels,
    vehicle: { view, whole: path, camera3d, hidden, part, apart, through },
    place: useTracePlace.getState().place,
    length: s.duration,
  }
}

/** To find out whether somebody has changed something. The length of a recording changes by itself. */
export const textOf = ({ length: _, ...look }: Look) => JSON.stringify(look)
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)

/** Lanes that hold the same signals as before stay the same ones, so that they are not drawn from nothing. */
export function keepLanes(old: Pane[]) {
  const { panes, yRanges, bands } = useWorkspace.getState()
  const left = new Map(old.map((p) => [p.signals.join(), p.id]))
  const names = new Map<string, string>()
  for (const p of panes) {
    const key = p.signals.join()
    const id = left.get(key)
    if (id) names.set(p.id, id)
    left.delete(key)
  }
  const named = (id: string) => names.get(id) ?? id
  useWorkspace.setState({
    panes: panes.map((p) => ({ ...p, id: named(p.id) })),
    yRanges: Object.fromEntries(Object.entries(yRanges).map(([key, range]) => { const at = key.indexOf('|'); return [named(key.slice(0, at)) + key.slice(at), range] })),
    bands: Object.fromEntries(Object.entries(bands).map(([id, ids]) => [named(id), ids])),
  })
}

/** Returns false when one of the recordings cannot be opened here. */
async function showCompared(list: Look['compared'], stopped: () => boolean): Promise<boolean> {
  const { compared, uncompare, shift } = useWorkspace.getState()
  for (const c of compared) if (!list.some((x) => x.id === c.id && x.letter === c.letter)) uncompare(c.id)
  let all = true
  for (const c of list) {
    const known = useWorkspace.getState().compared.find((x) => x.id === c.id)
    if (known) { if (known.offset !== c.offset) shift(c.id, c.offset) }
    else await addRecording(c.id, c.offset, c.letter, stopped).catch(() => { all = false })
    if (stopped()) break
  }
  return all
}

function showTime({ view, probes, probeCount, activeProbe }: Look['time'], length: number | null) {
  if (length !== null) useWorkspace.getState().setDuration(length)
  const { full } = useWorkspace.getState()
  if (!full) return
  const inside = (t: number) => Math.round(Math.min(Math.max(t, full.start), full.end))
  useWorkspace.setState({ view: view ? clampRange(view, full) : full, probeCount, activeProbe, ...(probes && { probes: { p1: inside(probes.p1), p2: inside(probes.p2) } }) })
}

/** Shows the same as another window. `last` is what was shown from there before: what is still the same in it is left alone. */
export async function showLook(look: Look, last: Look | null, groups: () => Group[], stopped: () => boolean): Promise<{ all: boolean }> {
  const others = !last || !same(look.compared, last.compared)
  const all = !others || await showCompared(look.compared, stopped)
  if (stopped()) return { all }
  const signals = groups()
  const drawn = others || !same(look.display, last.display)
  if (drawn) {
    const { panes } = useWorkspace.getState()
    apply(look.display, signals)
    keepLanes(panes)
  }
  if (drawn || !same([look.time, look.length], [last.time, last.length])) showTime(look.time, look.length)
  if (drawn || !same(look.chosen, last.chosen)) {
    const { signals: there } = useWorkspace.getState()
    const sources = [{ letter: undefined as string | null | undefined, groups: signals }, ...comparedSources()]
    const selected = look.chosen.selected.flatMap(({ recording, ...ref }) => {
      const id = findSignal(ref, sources.find((x) => x.letter === recording)?.groups ?? [])?.signal.id
      return id && there[id] ? [id] : []
    })
    useWorkspace.setState({ selected, active: selected.at(-1) ?? null, show: selected.length ? look.chosen.show : 'all' })
  }
  // After the selection, because a panel can have a signal of its own.
  if (!last || !same(look.panels, last.panels)) {
    emptyPanels(look.panels)
    applyPanels(look.panels, signals)
  }
  if (!last || !same(look.place, last.place)) useTracePlace.setState({ place: look.place, wanted: look.place })
  if (!last || !same(look.vehicle, last.vehicle)) useVehicle.setState(look.vehicle)
  return { all }
}

/** A panel without anything chosen is not in a display, and stays as it is there. Here it has to be as empty as in the other window. */
function emptyPanels({ events, xy, histogram, spectrum, table }: Panels) {
  if (!events) resetEvents()
  if (!xy) resetXy()
  if (!histogram) useHistogram.setState(useHistogram.getInitialState())
  if (!spectrum) useSpectrum.setState(useSpectrum.getInitialState())
  if (!table) useTable.setState(useTable.getInitialState())
}

const isRange = (r: unknown): r is Range => isObject(r) && Number.isFinite(r.start) && Number.isFinite(r.end) && (r.end as number) > (r.start as number)
const isPoint = (v: unknown): v is [number, number, number] => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite)
const listOf = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])
const isRow = (v: unknown): v is number => Number.isInteger(v) && (v as number) >= 0
const KINDS_CHOSEN: Chosen['kind'][] = ['signal', 'message', 'part']
const isKey = (v: unknown): v is string => typeof v === 'string' && v.length < 500

/** What this version understands of it. The other window can have a newer version, or can be wrong. */
export function parseLook(value: unknown): Look | null {
  if (!isObject(value)) return null
  const display = parseDisplay(value.display)
  if (!display) return null
  const time = isObject(value.time) ? value.time : {}
  const chosen = isObject(value.chosen) ? value.chosen : {}
  const vehicle = isObject(value.vehicle) ? value.vehicle : {}
  const place = isObject(value.place) ? value.place : {}
  const { probes } = time
  const camera = vehicle.camera3d
  return {
    display,
    compared: listOf(value.compared).filter((c): c is Look['compared'][number] => isObject(c) && /^[0-9a-f]{32}$/.test(String(c.id)) && LETTERS.includes(c.letter as string) && Number.isFinite(c.offset)),
    time: {
      view: isRange(time.view) ? time.view : null,
      probes: isObject(probes) && Number.isFinite(probes.p1) && Number.isFinite(probes.p2) ? { p1: probes.p1 as number, p2: probes.p2 as number } : null,
      probeCount: time.probeCount === 0 || time.probeCount === 1 ? time.probeCount : 2,
      activeProbe: time.activeProbe === 'p2' ? 'p2' : 'p1',
    },
    chosen: {
      selected: listOf(chosen.selected).filter(isRef) as Look['chosen']['selected'],
      show: chosen.show === 'color' || chosen.show === 'only' ? chosen.show : 'all',
    },
    panels: parsePanels(value.panels),
    vehicle: {
      view: (['path', 'follow', 'around', '3d', 'parts'] as const).find((x) => x === vehicle.view) ?? null,
      whole: vehicle.whole === true,
      camera3d: isObject(camera) && isPoint(camera.from) && isPoint(camera.to) ? { from: camera.from, to: camera.to } : null,
      hidden: listOf(vehicle.hidden).filter((x) => typeof x === 'string'),
      part: isObject(vehicle.part) && isKey(vehicle.part.id) && KINDS_CHOSEN.includes(vehicle.part.kind as Chosen['kind']) ? { kind: vehicle.part.kind as Chosen['kind'], id: vehicle.part.id } : null,
      apart: Number.isFinite(vehicle.apart) ? Math.min(Math.max(vehicle.apart as number, 0), 1) : 0,
      through: vehicle.through !== false,
    },
    place: {
      middle: isRow(place.middle) ? place.middle : null,
      selected: isObject(place.selected) && isRow(place.selected.row) && isRow(place.selected.frame) ? { row: place.selected.row, frame: place.selected.frame } : null,
      open: listOf(place.open).filter(isRow).slice(0, MOST_OPEN),
      time: Number.isFinite(place.time) ? place.time as number : null,
      fixedRow: isKey(place.fixedRow) ? place.fixedRow : null,
      fixedOpen: listOf(place.fixedOpen).filter(isKey).slice(0, MOST_OPEN),
    },
    length: Number.isFinite(value.length) && (value.length as number) > 0 ? value.length as number : null,
  }
}
