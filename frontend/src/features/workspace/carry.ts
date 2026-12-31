import { queryClient } from '../../api/queryClient'
import type { Group, Measurement } from '../../api/types'
import { useVehicle } from '../analysis/vehicle'
import { comparedSources, findSignal, type SignalRef, type Source } from './compare'
import { apply, createComputed, type Display, parseDisplay, type SavedPane, type Session } from './display'
import { forgetResults, reloadGroups } from './groups'
import { filesWith, type Lost, NOTHING, useOpenFiles } from './openFiles'
import { applyPanels, type Panels, parsePanels, refsOf } from './panels'
import { useLayout } from './shortcuts'
import { clampRange, type ProbeName, type Range, useWorkspace } from './store'

/**
 * Files that are open together have the same signals and view. When another one is shown, everything
 * that was chosen goes along: signals by their names, and times from the start of the recording.
 */
interface Time { view: Range | null; probes: Record<ProbeName, number> | null } // view null: the whole recording
interface Carried {
  from: string
  filename: string
  session: Session
  time: Time
  selected: SignalRef[] // the active one is the last
  look: Pick<ReturnType<typeof useWorkspace.getState>, 'show' | 'activeProbe'>
  legend: number | null
  vehicle: Pick<ReturnType<typeof useVehicle.getState>, 'view' | 'whole' | 'camera3d' | 'hidden'>
}

let carried: Carried | null = null

type Alias = { here: SignalRef; ref: SignalRef }
/** How it came into the shown file. What nobody has changed there goes on as it was before. */
let arrived: { id: string; asked: Time; got: Time; aliases: Alias[] } | null = null

const sameRange = (a: Range | null, b: Range | null) => a?.start === b?.start && a?.end === b?.end
const sameRef = (a: SignalRef, b: SignalRef) => a.name === b.name && a.group === b.group && a.source === b.source
const plainRef = ({ name, group, source }: SignalRef): SignalRef => ({ name, group, source })

/** What of a display a file does not have, and what is called differently there. */
export function split(display: Display, groups: Group[]): { lost: Lost; aliases: Alias[] } {
  const aliases: Alias[] = []
  const panes = display.panes.flatMap((pane, at) => {
    const isLost = pane.signals.map((ref) => {
      if (ref.recording) return false
      const found = findSignal(ref, groups)
      if (!found) return true
      const here = { name: found.signal.name, group: found.group.name, source: found.group.source }
      if (!sameRef(here, ref)) aliases.push({ here, ref: plainRef(ref) })
      return false
    })
    if (!isLost.includes(true)) return []
    const all = !isLost.includes(false)
    const beside = pane.signals.filter((_, i) => !isLost[i]).map((s) => s.name)
    return [{ ...pane, signals: pane.signals.filter((_, i) => isLost[i]), ...(all ? {} : { stacked: [], y: {} }), at, beside }]
  })
  const names = new Set(panes.flatMap((p) => p.signals.map((s) => s.name)))
  // Inputs of a computed signal can be computed too, so all of them are kept.
  return { lost: { panes, computed: display.computed.some((c) => names.has(c.name)) ? display.computed : [] }, aliases }
}

/** Puts back what the shown file does not have, into its old lane if that is still there. */
export function unite(display: Display, lost: Lost): Display {
  const panes: SavedPane[] = display.panes.map((p) => ({ ...p, signals: [...p.signals] }))
  for (const { at, beside, ...pane } of lost.panes) {
    const signals = pane.signals.filter((ref) => !panes.some((p) => p.signals.some((s) => !s.recording && sameRef(s, ref))))
    if (!signals.length) continue
    const home = panes.find((p) => p.signals.some((s) => !s.recording && beside.includes(s.name)))
    if (home) home.signals.push(...signals)
    else panes.splice(Math.min(at, panes.length), 0, { ...pane, signals, ...(signals.length < pane.signals.length && { stacked: [], y: {} }) })
  }
  return { ...display, panes, computed: [...display.computed, ...lost.computed.filter((c) => !display.computed.some((x) => x.name === c.name))] }
}

/** When the next file is one of those compared with, it changes places with the shown one. Times are those of the open recording, so all move. */
export function rebase(compared: Session['compared'], from: { id: string; filename: string }, to: string): { compared: Session['compared']; shift: number } {
  const next = compared.find((c) => c.id === to)
  if (!next) return { compared, shift: 0 }
  return { shift: next.offset, compared: compared.map((c) => (c === next ? { ...from, letter: c.letter, offset: 0 - next.offset } : { ...c, offset: c.offset - next.offset })) }
}

/** Takes everything along. To be called before the graph is emptied. */
export function leave(id: string, session: Session) {
  const { linked, lost } = useOpenFiles.getState()
  if (!linked) carried = null
  if (!linked || !filesWith(id).length) return
  const s = useWorkspace.getState()
  const came = arrived?.id === id ? arrived : null
  const original = <T extends SignalRef>(ref: T): T => ({ ...ref, ...came?.aliases.find((a) => sameRef(a.here, ref))?.ref })
  const own = { ...session, panes: session.panes.map((p) => ({ ...p, signals: p.signals.map((x) => (x.recording ? x : original(x))) })) }
  const probe = (name: ProbeName) => (came?.asked.probes && came.got.probes?.[name] === s.probes![name] ? came.asked.probes[name] : s.probes![name])
  const chosen = [...s.selected.filter((x) => x !== s.active), ...(s.active ? [s.active] : [])]
  const sources = new Map((queryClient.getQueryData<Group[]>(['channels', id]) ?? []).map((g) => [g.id, g.source]))
  carried = {
    from: id,
    filename: queryClient.getQueryData<Measurement>(['measurement', id])?.filename ?? '',
    session: { ...own, ...unite(own, lost) },
    time: {
      view: came && sameRange(s.view, came.got.view) ? came.asked.view : sameRange(s.view, s.full) ? null : s.view,
      probes: s.probes && { p1: probe('p1'), p2: probe('p2') },
    },
    selected: chosen.flatMap((x) => {
      const signal = s.signals[x]
      return signal && !signal.recording ? [original({ name: signal.name, group: signal.group, source: sources.get(signal.groupId) ?? '' })] : []
    }),
    look: { show: s.show, activeProbe: s.activeProbe },
    legend: useLayout.getState().legend,
    vehicle: (({ view, whole, camera3d, hidden }) => ({ view, whole, camera3d, hidden }))(useVehicle.getState()),
  }
}

/** What comes from the file that was shown before, if this one is open together with it. */
export function arriving(id: string): Carried | null {
  if (!carried || carried.from === id || !useOpenFiles.getState().linked) return null
  const files = filesWith(id)
  // A file that was closed just now is not in the list any more.
  if (!files.length && !useOpenFiles.getState().files.some((f) => f.id === id)) return null
  const { compared, shift } = rebase(carried.session.compared, { id: carried.from, filename: carried.filename }, id)
  const move = (t: number) => t - shift
  const { view, probes } = carried.time
  return {
    ...carried, session: { ...carried.session, compared },
    time: { view: view && { start: move(view.start), end: move(view.end) }, probes: probes && { p1: move(probes.p1), p2: move(probes.p2) } },
  }
}

/** Creates the computed signals that this file does not have, as a display does. */
export async function prepare({ session }: Carried, id: string, groups: Group[], mine: boolean): Promise<Group[]> {
  if (!mine || !groups.length || !session.computed.length) return groups
  const now = await createComputed(session, id, groups, () => reloadGroups(id), refsOf(parsePanels(session.panels))).catch(() => groups)
  if (now !== groups) forgetResults(id)
  return now
}

/** The identifiers of the diagnostics belong to one recording. In another one they would hide its ECUs. */
export const withOwnIdentifiers = (panels: Panels, own: Partial<Session> | null): Panels =>
  (panels.diagnostics ? { ...panels, diagnostics: { ...panels.diagnostics, links: parsePanels(own?.panels).diagnostics?.links ?? '' } } : panels)

/** Shows the same as in the file before. `own` is how this file was left. Returns a function that stops waiting for its length. */
export function arrive(c: Carried, id: string, groups: Group[], own: Partial<Session> | null, others: Source[] = comparedSources()): () => void {
  carried = null
  // Nothing was drawn before, so this file keeps its own signals.
  const usual = c.session.panes.length ? null : parseDisplay(own)
  const display: Display = usual ?? c.session
  const { lost, aliases } = usual ? { lost: NOTHING, aliases: [] } : split(display, groups)
  useOpenFiles.setState({ lost })
  apply(display, groups, others)
  const { signals } = useWorkspace.getState()
  const selected = c.selected.flatMap((ref) => { const found = findSignal(ref, groups)?.signal.id; return found && signals[found] ? [found] : [] })
  useWorkspace.setState({ selected, active: selected.at(-1) ?? null, show: selected.length ? c.look.show : 'all', ...(!selected.length && { single: false }) })
  useWorkspace.getState().setProbeCount(c.session.probeCount ?? 2)
  applyPanels(withOwnIdentifiers(parsePanels(c.session.panels), own), groups) // after the selection, because a panel can have a signal of its own
  useLayout.setState({ legend: c.legend })
  useVehicle.setState(c.vehicle)

  const known = Number(own?.full?.end)
  if (known > 0) useWorkspace.getState().setDuration(known) // an MF4 file can be known from the last time
  const place = () => {
    const { full, probes: usualProbes } = useWorkspace.getState()
    const { view, probes } = c.time
    const inside = (t: number) => Math.round(Math.min(Math.max(t, full!.start), full!.end))
    useWorkspace.setState({
      view: view ? clampRange(view, full!) : full, probes: probes ? { p1: inside(probes.p1), p2: inside(probes.p2) } : usualProbes,
      activeProbe: c.look.activeProbe, history: [], seeking: !view,
    })
    const now = useWorkspace.getState()
    arrived = { id, asked: c.time, got: { view: now.view, probes: now.probes }, aliases }
  }
  arrived = null
  if (useWorkspace.getState().full) { place(); return () => {} }
  // The length is only known when the first signal is read.
  const stop = useWorkspace.subscribe((s) => { if (s.full) { stop(); place() } })
  return stop
}

/** After a DBC file was attached, some of the missing signals can be there. */
export function bringBack(id: string, groups: Group[]) {
  const { lost, linked } = useOpenFiles.getState()
  if (!linked || !lost.panes.length || !filesWith(id).length) return
  const { axisMode, single, yAxis, samples, method } = useWorkspace.getState()
  const display: Display = { version: 1, panes: lost.panes, computed: lost.computed, axisMode, single, yAxis, samples, method }
  const still = split(display, groups).lost
  const count = (x: Lost) => x.panes.reduce((n, p) => n + p.signals.length, 0)
  if (count(still) === count(lost)) return
  apply(display, groups, [], true)
  // `at` and `beside` are those of the first time.
  useOpenFiles.setState({ lost: { ...still, panes: still.panes.map((p) => ({ ...p, at: lost.panes[p.at]!.at, beside: [...lost.panes[p.at]!.beside, ...p.beside] })) } })
}
