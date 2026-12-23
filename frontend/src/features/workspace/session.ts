import { useEffect, useRef } from 'react'
import type { Group } from '../../api/types'
import { addRecording } from './compare'
import { useBus } from '../analysis/bus'
import { useEvents } from '../analysis/events'
import { useXy } from '../analysis/xy'
import { useTrace } from '../trace/state'
import { apply, capture, parseDisplay, type Session } from './display'
import { applyPanels, capturePanels, parsePanels } from './panels'
import { useLayout } from './shortcuts'
import { clampRange, LETTERS, type Range, useWorkspace } from './store'

/** Every recording opens as it was left, in this browser. */
const PREFIX = 'session:'
const MOST = 30

const keys = () => Object.keys(localStorage).filter((k) => k.startsWith(PREFIX))
const ageOf = (key: string) => { try { return Number(JSON.parse(localStorage.getItem(key)!).at) || 0 } catch { return 0 } }

export function saveSession(id: string, groups: Group[]) {
  const s = useWorkspace.getState()
  try {
    // Reading all sessions takes time, so old ones are only looked for when a new one comes.
    if (localStorage.getItem(PREFIX + id) === null) {
      keys().map((k) => [ageOf(k), k] as const).sort(([a], [b]) => b - a).slice(MOST - 1).forEach(([, k]) => localStorage.removeItem(k))
    }
    const panels = capturePanels(groups)
    delete panels.bus?.limit // remembered for all recordings
    const session: Session = { ...capture(s, groups), at: Date.now(), full: s.duration === null ? null : { start: 0, end: s.duration }, compared: s.compared.map(({ id, letter, filename, offset }) => ({ id, letter, filename, offset })), view: s.view, probes: s.probes, probeCount: s.probeCount, panels }
    localStorage.setItem(PREFIX + id, JSON.stringify(session))
  } catch { /* storage full or not available: the recording just opens empty next time */ }
}

const isRange = (r: unknown): r is Range => !!r && Number.isFinite((r as Range).start) && Number.isFinite((r as Range).end) && (r as Range).end > (r as Range).start

function readSession(id: string): Partial<Session> | null {
  try { return JSON.parse(localStorage.getItem(PREFIX + id) ?? 'null') } catch { return null /* damaged */ }
}

/** Loads the recordings that this one was compared with. One of them can be deleted meanwhile. */
async function restoreCompared(id: string, stopped: () => boolean) {
  const list = readSession(id)?.compared
  if (!Array.isArray(list)) return
  const lost: string[] = []
  for (const c of list) {
    if (!c || typeof c.id !== 'string' || !Number.isFinite(c.offset) || !LETTERS.includes(c.letter)) continue
    await addRecording(c.id, c.offset, c.letter, stopped).catch(() => { lost.push(String(c.filename)) })
    if (stopped()) return
  }
  if (lost.length) useLayout.setState({ notice: `No longer available to compare with: ${lost.join(', ')}.` })
}

export function restoreSession(id: string, groups: Group[]) {
  const saved = readSession(id)
  const display = parseDisplay(saved)
  if (!saved || !display) return
  apply(display, groups)
  const { full, view, probes, probeCount, bottom, pins, panels } = saved
  // The length of an MF4 file can be known from the last time but not to the server yet.
  if (isRange(full) && isRange(view) && probes && Number.isFinite(probes.p1) && Number.isFinite(probes.p2)) {
    useWorkspace.getState().setDuration(full.end)
    const { full: now, setProbe, activeProbe } = useWorkspace.getState()
    setProbe('p1', probes.p1)
    setProbe('p2', probes.p2)
    useWorkspace.setState({ view: clampRange(view, now!), activeProbe })
  }
  useWorkspace.getState().setProbeCount(probeCount === 0 || probeCount === 1 ? probeCount : 2)
  applyPanels(parsePanels(panels ?? { bottom, trace: { pins } }), groups)
}

let pending: (() => void) | null = null

/** Saves what has changed in the last moment. To be called before the graph is emptied. */
export function flushSession() {
  pending?.()
  pending = null
}

/** Restores the session as soon as the signals are known, and saves it after every change. */
export function useSession(id: string, groups: Group[] | undefined) {
  const latest = useRef(groups)
  latest.current = groups
  const ready = !!groups
  useEffect(() => {
    if (!ready) return
    let timer = 0
    let stopped = false
    let stops: (() => void)[] = []
    const save = () => { clearTimeout(timer); timer = 0; pending = null; saveSession(id, latest.current!) }
    const later = () => { timer ||= window.setTimeout(save, 800); pending = save }
    const start = () => {
      restoreSession(id, latest.current!)
      stops = [useWorkspace, useLayout, useTrace, useEvents, useBus, useXy].map((store) => store.subscribe(later))
    }
    if (readSession(id)?.compared?.length) restoreCompared(id, () => stopped).then(() => { if (!stopped) start() })
    else start()
    addEventListener('pagehide', flushSession)
    return () => { stopped = true; stops.forEach((stop) => stop()); clearTimeout(timer); pending = null; removeEventListener('pagehide', flushSession) }
  }, [id, ready])
}
