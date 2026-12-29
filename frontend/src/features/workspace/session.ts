import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, Measurement, User } from '../../api/types'
import { addBeside, addRecording, mainFirst } from './compare'
import { useBus } from '../analysis/bus'
import { useDiagnostics } from '../analysis/diagnostics'
import { setOpened } from '../analysis/manySearch'
import { useEvents } from '../analysis/events'
import { useHistogram, useSpectrum, useTable } from '../analysis/values'
import { useXy } from '../analysis/xy'
import { isGuest } from '../live/state'
import { useTrace } from '../trace/state'
import { arrive, arriving, bringBack, leave, prepare } from './carry'
import { apply, capture, isObject, parseDisplay, type Session } from './display'
import { openStandard } from './openDisplay'
import { applyPanels, capturePanels, parsePanels } from './panels'
import { useLayout } from './shortcuts'
import { clampRange, LETTERS, type Range, useWorkspace } from './store'

/**
 * Every recording opens as this user has left it, on any PC: the server keeps the state. The browser has a copy
 * for the case that the server did not get the last changes.
 */
const PREFIX = 'session:'
const MOST = 30

const keys = () => Object.keys(localStorage).filter((k) => k.startsWith(PREFIX))
const ageOf = (key: string) => { try { return Number(JSON.parse(localStorage.getItem(key)!).at) || 0 } catch { return 0 } }

const me = () => queryClient.getQueryData<{ user: User }>(['me'])?.user.id

let begun = false // see `Session`
function sessionNow(groups: Group[]): Session {
  const s = useWorkspace.getState()
  begun ||= s.panes.length > 0
  const panels = capturePanels(groups)
  delete panels.bus?.limit // remembered for all recordings
  const compared = s.compared.map(({ id, letter, filename, offset }) => ({ id, letter, filename, offset }))
  const full = s.duration === null ? null : { start: 0, end: s.duration }
  return { ...capture(s, groups), at: Date.now(), full, compared, view: s.view, probes: s.probes, probeCount: s.probeCount, panels, begun, user: me() }
}

export function saveSession(id: string, groups: Group[]) {
  const session = sessionNow(groups)
  unsent = { id, session }
  sending ??= setTimeout(sendSession, SEND)
  try {
    // Reading all sessions takes time, so old ones are only looked for when a new one comes.
    if (localStorage.getItem(PREFIX + id) === null) {
      keys().map((k) => [ageOf(k), k] as const).sort(([a], [b]) => b - a).slice(MOST - 1).forEach(([, k]) => localStorage.removeItem(k))
    }
    localStorage.setItem(PREFIX + id, JSON.stringify(session))
  } catch { /* storage full or not available: only the server has it */ }
}

const SEND = 3000 // ms after a change
let unsent: { id: string; session: Session } | null = null
let sending: ReturnType<typeof setTimeout> | undefined

/** Without an answer, the copy in this browser is not marked as sent, and is used and sent when the recording is opened again. */
export async function sendSession(keepalive: unknown = false) {
  clearTimeout(sending)
  sending = undefined
  const now = unsent
  unsent = null
  if (!now) return
  try {
    const { user: _, ...content } = now.session
    await api.saveView(now.id, content, keepalive === true)
    if (readSession(now.id)?.at === now.session.at) localStorage.setItem(PREFIX + now.id, JSON.stringify({ ...now.session, sent: true }))
  } catch { /* not reached, too large for a page that is closed, or the recording is gone */ }
}

/** The state to open. Clocks of two PCs differ, so they are only compared when the server did not get the last changes. */
export function choose(copy: Partial<Session> | null, server: Partial<Session> | null, user: string | undefined): Partial<Session> | null {
  if (!copy || copy.user !== user) return server // of somebody else
  return server && (copy.sent || Number(server.at) >= Number(copy.at)) ? server : copy
}

const isRange = (r: unknown): r is Range => !!r && Number.isFinite((r as Range).start) && Number.isFinite((r as Range).end) && (r as Range).end > (r as Range).start

export function readSession(id: string): Partial<Session> | null {
  try { return JSON.parse(localStorage.getItem(PREFIX + id) ?? 'null') } catch { return null /* damaged */ }
}

/** Loads the recordings that this one was compared with. One of them can be deleted meanwhile. */
async function restoreCompared(list: unknown, stopped: () => boolean) {
  if (!Array.isArray(list)) return
  const lost: string[] = []
  for (const c of list) {
    if (!c || typeof c.id !== 'string' || !Number.isFinite(c.offset) || !LETTERS.includes(c.letter)) continue
    await addRecording(c.id, c.offset, c.letter, stopped).catch(() => { lost.push(String(c.filename)) })
    if (stopped()) return
  }
  if (lost.length) useLayout.setState({ notice: `No longer available to compare with: ${lost.join(', ')}.` })
}

export function restoreSession(saved: Partial<Session> | null, groups: Group[]) {
  const display = parseDisplay(saved)
  if (!saved || !display) return
  apply(display, groups)
  const { full, view, probes, probeCount, panels } = saved
  // The length of an MF4 file can be known from the last time but not to the server yet.
  if (isRange(full) && isRange(view) && probes && Number.isFinite(probes.p1) && Number.isFinite(probes.p2)) {
    useWorkspace.getState().setDuration(full.end)
    const { full: now, setProbe, activeProbe } = useWorkspace.getState()
    setProbe('p1', probes.p1)
    setProbe('p2', probes.p2)
    useWorkspace.setState({ view: clampRange(view, now!), activeProbe, seeking: false })
  }
  useWorkspace.getState().setProbeCount(probeCount === 0 || probeCount === 1 ? probeCount : 2)
  applyPanels(parsePanels(panels), groups)
}

let pending: (() => void) | null = null
let remember: (() => void) | null = null
/** Remembers what is shown now, also when nothing changes any more. */
export const keepSession = () => remember?.()

/** Saves what has changed in the last moment. To be called before the graph is emptied. */
export function flushSession(closing: unknown = false) {
  pending?.()
  pending = null
  return sendSession(closing)
}
const closed = () => void flushSession(true)

let shown: string | null = null // its state is in the graph
/** When another file is shown. To be called before the graph is emptied. */
export function leaveSession(id: string) {
  const groups = queryClient.getQueryData<Group[]>(['channels', id])
  if (shown === id && groups) leave(id, sessionNow(groups))
  return flushSession()
}

let wanted: { id: string; show: (groups: Group[]) => void } | null = null
/** Opens a recording and shows something in it, such as what a check has found. */
export function openWith(id: string, show: (groups: Group[]) => void) {
  wanted = { id, show }
  location.hash = `#/m/${id}`
}

/** Opens one file with the others beside it: one graph, one time axis and one assistant for all of them. The files stay as they are. */
export function openInOneWindow(files: Measurement[]) {
  const [main, ...others] = mainFirst(files)
  if (!main) return
  openWith(main.id, () => {
    addBeside(main.id, others.map((m) => m.id)).then(() => useLayout.setState({ list: true }), (error: Error) => useLayout.setState({ notice: error.message }))
  })
}

/** Restores the session as soon as the signals are known, and saves it after every change. True when nothing more is opened by itself. */
export function useSession(id: string, groups: Group[] | undefined): boolean {
  const latest = useRef(groups)
  latest.current = groups
  const view = useQuery({ queryKey: ['view', id], queryFn: () => api.view(id), staleTime: Infinity, gcTime: 0, retry: 1 })
  const ready = !!groups && !view.isPending
  const server = useRef(view.data)
  server.current = view.data
  const [started, setStarted] = useState('')
  useEffect(() => {
    if (!ready) return
    const content = server.current?.content
    const copy = readSession(id)
    const own = choose(copy, isObject(content) ? content : null, me())
    const carried = arriving(id)
    const saved = carried?.session ?? own
    const drawn = (x: Partial<Session> | null) => !!x?.panes?.length
    begun = drawn(saved) || drawn(own) || !!own?.begun
    let timer = 0
    let stopped = false
    const stops: (() => void)[] = []
    const save = () => { clearTimeout(timer); timer = 0; pending = null; saveSession(id, latest.current!) }
    const later = () => {
      if (isGuest()) return // it is the view of somebody else
      timer ||= window.setTimeout(save, 800)
      pending = save
    }
    const start = (groups = latest.current!) => {
      if (carried) { stops.push(arrive(carried, id, groups, own)); later() }
      else restoreSession(saved, groups)
      shown = id
      remember = later
      if (saved && saved === copy && !saved.sent) later() // the server did not get it
      stops.push(...[useWorkspace, useLayout, useTrace, useEvents, useBus, useDiagnostics, useXy, useHistogram, useSpectrum, useTable].map((store) => store.subscribe(later)))
      setStarted(id)
    }
    if (carried) {
      const mine = queryClient.getQueryData<Measurement>(['measurement', id])?.mine ?? false
      void restoreCompared(saved?.compared, () => stopped).then(() => (stopped ? [] : prepare(carried, id, latest.current!, mine))).then((groups) => { if (!stopped) start(groups) })
    } else if (saved?.compared?.length) restoreCompared(saved.compared, () => stopped).then(() => { if (!stopped) start() })
    else start()
    addEventListener('pagehide', closed)
    return () => { stopped = true; shown = remember = null; setOpened(null); stops.forEach((stop) => stop()); clearTimeout(timer); pending = null; removeEventListener('pagehide', closed); setStarted('') }
  }, [id, ready])

  useEffect(() => { if (started === id && groups) bringBack(id, groups) }, [id, started, groups])

  const [complete, setComplete] = useState<string | null>(null)
  // The graph is as it was left. A CAN log has no signals before its DBC is attached.
  const some = !!groups?.length
  useEffect(() => {
    if (started !== id) return
    let stopped = false
    const begin = async () => {
      const m = queryClient.getQueryData<Measurement>(['measurement', id])
      if (some && !begun && m?.workspace_id) {
        const displays = await api.displays(m.workspace_id).catch(() => [])
        const gone = () => stopped || useWorkspace.getState().panes.length > 0 // the user was faster
        if (!gone() && await openStandard(displays, id, latest.current!, m.mine, gone).catch(() => false)) begun = true
      }
      if (stopped) return
      setComplete(id)
      setOpened(id, () => latest.current!) // shows a hit of a search in many recordings
      if (wanted?.id !== id) return
      wanted.show(latest.current!)
      wanted = null
    }
    void begin()
    return () => { stopped = true }
  }, [id, started, some])
  return complete === id
}
