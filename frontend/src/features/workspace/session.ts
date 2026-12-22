import { useEffect, useRef } from 'react'
import type { Group } from '../../api/types'
import { apply, capture, parseDisplay, type Session } from './display'
import { useLayout } from './shortcuts'
import { type Range, useWorkspace } from './store'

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
    const session: Session = { ...capture(s, groups), at: Date.now(), full: s.full, view: s.view, probes: s.probes, bottom: useLayout.getState().bottom }
    localStorage.setItem(PREFIX + id, JSON.stringify(session))
  } catch { /* storage full or not available: the recording just opens empty next time */ }
}

const isRange = (r: unknown): r is Range => !!r && Number.isFinite((r as Range).start) && Number.isFinite((r as Range).end) && (r as Range).end > (r as Range).start

export function restoreSession(id: string, groups: Group[]) {
  let saved: Partial<Session> | null = null
  try { saved = JSON.parse(localStorage.getItem(PREFIX + id) ?? 'null') } catch { /* damaged */ }
  const display = parseDisplay(saved)
  if (!saved || !display) return
  apply(display, groups)
  const { full, view, probes, bottom } = saved
  // The length of an MF4 file can be known from the last time but not to the server yet.
  if (isRange(full) && isRange(view) && probes && Number.isFinite(probes.p1) && Number.isFinite(probes.p2)) {
    const known = useWorkspace.getState().full
    useWorkspace.setState({ full: known && known.end > full.end ? known : full, view, probes: { p1: probes.p1, p2: probes.p2 } })
  }
  const { canLog } = useLayout.getState()
  const panels = ['statistics', 'events', 'xy', ...(canLog ? ['trace', 'bus'] : [])]
  if (bottom === null || panels.includes(bottom as string)) useLayout.setState({ bottom })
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
    restoreSession(id, latest.current!)
    let timer = 0
    const save = () => { clearTimeout(timer); timer = 0; pending = null; saveSession(id, latest.current!) }
    const later = () => { timer ||= window.setTimeout(save, 800); pending = save }
    const stops = [useWorkspace.subscribe(later), useLayout.subscribe(later)]
    addEventListener('pagehide', flushSession)
    return () => { stops.forEach((stop) => stop()); clearTimeout(timer); pending = null; removeEventListener('pagehide', flushSession) }
  }, [id, ready])
}
