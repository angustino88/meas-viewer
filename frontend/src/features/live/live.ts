import { useEffect } from 'react'
import { ApiError, api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group, LiveAnswer } from '../../api/types'
import { formatSeconds } from '../../shared/format'
import { reloadBookmarks } from '../analysis/bookmarks'
import { useBus } from '../analysis/bus'
import { useDiagnostics } from '../analysis/diagnostics'
import { useEvents } from '../analysis/events'
import { stopPlay } from '../analysis/play'
import { useHistogram, useSpectrum, useTable } from '../analysis/values'
import { useVehicle } from '../analysis/vehicle'
import { useXy } from '../analysis/xy'
import { useTrace, useTracePlace } from '../trace/state'
import { forgetResults, reloadGroups } from '../workspace/groups'
import { flushSession, keepSession } from '../workspace/session'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { type Look, lookNow, parseLook, showLook, textOf } from './look'
import { pointerNow } from './pointer'
import { leads, liveAddress, useLive } from './state'

/**
 * A live session: people look at one recording together. One window has control and sends what it shows, and the others
 * show the same. Who changes something without control looks around alone from then on, until he or she follows again.
 *
 * Every window asks the server twice a second. The answer says who is there, where the others point, and what is new.
 */
const TOGETHER = 500 // ms from one question to the next
const ALONE = 2000 // nobody waits for it
const SETTLE = 100 // after a change, before it is looked at
const MARKED = 6000 // how long “look here” stays

const nameOf = (client: string | null) => useLive.getState().people.find((p) => p.client === client)?.name
const newClient = () => [...crypto.getRandomValues(new Uint8Array(16))].map((x) => x.toString(16).padStart(2, '0')).join('')

let running: { lead: () => void; follow: () => void } | null = null
export const takeControl = () => running?.lead()
/** Back to what the one with control shows. */
export const follow = () => running?.follow()

export const joinLive = (id: string) => { useLayout.setState({ live: false }); location.hash = liveAddress(id) }

let keep = false
/** Without `keepView`, the own view of the time before comes back. */
export function leaveLive(keepView = false) {
  const { recording } = useLive.getState()
  keep = keepView
  // Not a new entry in the history: "back" would join again.
  location.replace(`#/m/${recording ?? /[0-9a-f]{32}/.exec(location.hash)?.[0]}`)
}

/** Somebody has attached a file or changed a computed signal. */
async function signalsChanged(id: string) {
  await reloadGroups(id)
  for (const kind of ['attachments', 'frames', 'bus', 'names', 'diagnostics', 'diagnostic', 'did-signals']) void queryClient.invalidateQueries({ queryKey: [kind, id] })
  void forgetResults(id)
}

/** Takes part until the returned function is called. */
export function startLive(id: string): () => void {
  const client = newClient()
  const groups = () => queryClient.getQueryData<Group[]>(['channels', id]) ?? []
  let stopped = false
  let joined = false
  let busy = Promise.resolve() // one question after the other
  let timer: ReturnType<typeof setTimeout> | undefined
  let seq = 0
  let sent = '' // what the others know of this window
  let remote: Look | null = null // what the one with control shows
  let shown: Look | null = null // what of it was shown here last
  let own = '' // what that looked like here. Anything else was done in this window
  let touched = false // by this person, since then
  let showing = false
  const known: { bookmarks: string | null; signals: string | null } = { bookmarks: null, signals: null }

  /** Panels also change something by themselves, for example when a signal is selected. Only what a person does counts. */
  const touch = (e: Event) => { if (!pointsOut(e) && (e.type !== 'pointermove' || (e as PointerEvent).buttons)) touched = true }
  const TOUCHES = ['pointerdown', 'pointermove', 'wheel', 'keydown', 'drop']

  function check() {
    if (showing || !shown || leads() || !useLive.getState().following) return
    const now = textOf(lookNow(groups()))
    if (now === own) return
    if (touched) useLive.setState({ following: false })
    else own = now
  }
  let checking: ReturnType<typeof setTimeout> | undefined
  const changed = () => { checking ??= setTimeout(() => { checking = undefined; check() }, SETTLE) }

  async function show() {
    check()
    if (!remote || remote === shown || leads() || !useLive.getState().following) return
    if (!useLive.getState().before) {
      stopPlay()
      void flushSession()
      useLive.setState({ before: { recording: id, look: lookNow(groups()) } })
      useLayout.setState({ notice: null, toast: null }) // about the own view, for example that a display was opened
    }
    const look = remote
    showing = true
    const { all } = await showLook(look, shown, groups, () => stopped).finally(() => { showing = false })
    if (stopped) return
    if (!all) useLayout.setState({ notice: `${nameOf(useLive.getState().leader) ?? 'Somebody'} compares with a recording that you cannot open. Its signals are missing here.` })
    shown = look
    touched = false
    own = textOf(lookNow(groups()))
  }

  async function receive(answer: LiveAnswer) {
    if (stopped) return
    const led = leads()
    const { people, following } = useLive.getState()
    const mine = answer.leader === client
    seq = answer.seq
    if (answer.state && !mine) remote = parseLook(answer.state) ?? remote
    if (led && !mine) void flushSession() // from now on, the graph is not the own one
    useLive.setState({ recording: id, client, leader: answer.leader, people: answer.people, connected: true, ...((mine || led) && { following: true }) })
    // Who follows sees the mark itself. Somebody else can be anywhere.
    const marked = following ? undefined : answer.people.find((p) => p.client !== client && p.mark && JSON.stringify(p.mark) !== JSON.stringify(people.find((x) => x.client === p.client)?.mark))
    if (marked) useLayout.setState({ toast: `${marked.name} shows ${[useWorkspace.getState().signals[marked.mark!.signal ?? '']?.name ?? 'a place', marked.mark!.t !== null && `at ${formatSeconds(marked.mark!.t, 3)} s`].filter(Boolean).join(' ')}` })
    const { bookmarks, signals } = known
    Object.assign(known, { bookmarks: answer.bookmarks, signals: answer.signals })
    // Who joins could have opened the page long ago.
    if (answer.bookmarks !== bookmarks && (bookmarks !== null || !mine)) void reloadBookmarks(id)
    if (answer.signals !== signals && (signals !== null || !mine)) await signalsChanged(id).catch(() => { known.signals = null }) // tried again with the next answer
    if (!stopped) await show()
    if (!stopped && led && !mine && answer.leader) useLayout.setState({ toast: `${nameOf(answer.leader)} has control now` })
  }

  /** Returns whether to go on asking. */
  function failed(error: unknown): boolean {
    if (stopped) return false
    if (!(error instanceof ApiError)) { console.error(error); return true }
    if (joined && (error.status === 0 || error.status >= 500)) { useLive.setState({ connected: false }); return true }
    if (error.status === 401) return false // the page to sign in comes
    leaveLive()
    useLayout.setState({ notice: error.message })
    return false
  }

  /** Does something with the server, then asks again after a while. */
  function next(work: () => Promise<void>) {
    clearTimeout(timer)
    busy = busy.then(async () => {
      if (stopped) return
      const goOn = await work().then(() => true, failed)
      clearTimeout(timer)
      if (goOn && !stopped) timer = setTimeout(() => next(ask), useLive.getState().people.length > 1 ? TOGETHER : ALONE)
    })
  }

  async function join() {
    const look = lookNow(groups())
    const answer = await api.joinLive(id, client, look)
    joined = true
    sent = JSON.stringify(look)
    await receive(answer)
  }

  async function ask() {
    check()
    const look = leads() ? lookNow(groups()) : null
    const text = look && JSON.stringify(look)
    const news = text !== null && text !== sent
    try {
      const answer = await api.syncLive(id, { client, known: seq, following: useLive.getState().following, pointer: pointerNow(), mark: useLive.getState().mark, ...(news && { state: look }) })
      if (news) sent = text
      await receive(answer)
    } catch (error) {
      if (!news || !(error instanceof ApiError) || error.status !== 413) throw error
      sent = text // not again and again
      useLayout.setState({ notice: 'This view is too large for a live session, so the others do not see it. Remove some signals.' })
    }
  }

  async function lead() {
    const look = lookNow(groups())
    const answer = await api.leadLive(id, client, look)
    sent = JSON.stringify(look)
    shown = null
    await receive(answer)
    keepSession() // from now on, it is the own view
  }

  /** Alt+click in the graph or its legend: “look here”. It selects nothing and moves nothing. */
  const pointsOut = (e: Event) => 'altKey' in e && !!e.altKey && e.type !== 'keydown' && !!(e.target as Element | null)?.closest?.('.graph-stage')
  let marking: ReturnType<typeof setTimeout> | undefined
  function pointOut(e: Event) {
    if (!pointsOut(e)) return
    e.preventDefault()
    e.stopPropagation()
    const mark = e.type === 'click' ? pointerNow() : null
    if (!mark) return
    useLive.setState({ mark })
    clearTimeout(marking)
    marking = setTimeout(() => useLive.setState({ mark: null }), MARKED)
    next(ask) // at once
  }

  const goodbye = () => { if (joined) void api.leaveLive(id, client).catch(() => {}) } // else the server notices it after a while
  const stops: (() => void)[] = []
  // Not at once, because React starts effects twice in development.
  timer = setTimeout(() => {
    for (const type of TOUCHES) {
      addEventListener(type, touch, { capture: true, passive: true })
      stops.push(() => removeEventListener(type, touch, { capture: true }))
    }
    for (const type of ['click', 'dblclick']) {
      addEventListener(type, pointOut, { capture: true })
      stops.push(() => removeEventListener(type, pointOut, { capture: true }))
    }
    addEventListener('pagehide', goodbye)
    stops.push(() => removeEventListener('pagehide', goodbye))
    stops.push(...[useWorkspace, useLayout, useTrace, useTracePlace, useEvents, useBus, useDiagnostics, useXy, useHistogram, useSpectrum, useTable, useVehicle].map((store) => store.subscribe(changed)))
    next(join)
  })
  running = {
    lead: () => next(lead),
    follow: () => {
      own = textOf(lookNow(groups())) // what was done alone is over
      touched = false
      shown = null
      useLive.setState({ following: true })
      next(async () => { await show(); await ask() })
    },
  }
  return () => {
    stopped = true
    running = null
    clearTimeout(timer)
    clearTimeout(checking)
    clearTimeout(marking)
    stops.forEach((stop) => stop())
    void busy.then(goodbye) // else a question that is still on its way would join again
    const { before } = useLive.getState()
    useLive.setState({ ...useLive.getInitialState(), before })
  }
}

/** After leaving, while the recording stays open. */
async function comeBack(id: string) {
  const { before } = useLive.getState()
  useLive.setState({ before: null })
  if (before?.recording !== id) return
  if (keep) return keepSession()
  await showLook(before.look, null, () => queryClient.getQueryData<Group[]>(['channels', id]) ?? [], () => location.hash !== `#/m/${id}`)
  useLayout.setState({ toast: 'Your own view is back' })
}

/** `ready`: the recording is shown as this person has left it. `live`: the address says to take part. */
export function useLiveSession(id: string, ready: boolean, live: boolean) {
  useEffect(() => { if (ready && live) return startLive(id) }, [id, ready, live])
  useEffect(() => {
    if (!live) void comeBack(id)
    keep = false
  }, [id, live])
}
