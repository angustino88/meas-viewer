import { ApiError, api } from '../../api/client'
import type { LiveAnswer, LivePointer, Room } from '../../api/types'
import { useLayout } from '../workspace/shortcuts'
import { leads, useLive, withoutSession } from './state'

/**
 * A session: people work on one thing together. One window has control and sends what it shows, and the others show the
 * same. Who changes something without control works alone from then on, until he or she follows again.
 *
 * Control goes from one to the other in order: who wants it asks, and the one who has it answers. See app/services/live.py.
 *
 * Every window asks the server twice a second. The answer says who is there, where the others point, and what is new.
 */
export interface Shared<L> {
  room: Room
  /** What this window shows. */
  now: () => L
  /** To find out whether somebody has changed something here. */
  text: (look: L) => string
  /** Of what another window has sent. */
  parse: (value: unknown) => L | null
  /** Shows what somebody else shows. `last` is what was shown here before of it. Returns what cannot be shown. */
  show: (look: L, last: L | null, stopped: () => boolean) => Promise<string | null>
  /** Before something of somebody else is shown for the first time. */
  begin?: () => void
  /** The graph is the own one until now, or from now on. */
  own?: (from: boolean) => void
  /** What to do when somebody has changed what is saved. The names are those of the server. */
  changed: Record<string, () => Promise<unknown> | void>
  /** Calls it after every change of what is shown. Returns the way to stop. */
  watch: (changed: () => void) => (() => void)[]
  pointer: () => LivePointer | null
  /** Where Alt+click shows the others a place, and what that is called. */
  marks?: { on: string; name: (mark: LivePointer) => string }
}

const TOGETHER = 500 // ms from one question to the next
const ALONE = 2000 // nobody waits for it
const SETTLE = 100 // after a change, before it is looked at
const MARKED = 6000 // how long “look here” stays

export const nameOf = (client: string | null) => useLive.getState().people.find((p) => p.client === client)?.name
const newClient = () => [...crypto.getRandomValues(new Uint8Array(16))].map((x) => x.toString(16).padStart(2, '0')).join('')
const toast = (text: string) => useLayout.setState({ toast: text })

interface Running { lead: () => void; follow: () => void; stay: () => void; withdraw: () => void; do: (what: (room: Room, client: string) => Promise<LiveAnswer>) => void }
let running: Running | null = null
/** Asks the one with control for it. Without an answer, or when nobody has it, it comes at once. */
export const takeControl = () => running?.lead()
export const stopAsking = () => running?.withdraw()
/** Gives control to somebody, or says no to who has asked. */
export const answerTo = (client: string, give: boolean) => running?.do((room, own) => api.answerLive(room, own, client, give))
/** Asks all who work alone to look. */
export const callAll = () => running?.do(api.callLive)
/** Back to what the one with control shows. */
export const follow = () => running?.follow()
/** Goes on alone, although somebody has called. */
export const stay = () => running?.stay()

type Before = ReturnType<typeof useLive.getState>

let keep = false
/** Without `keepView`, the own view of the time before comes back. */
export function leaveLive(keepView = false) {
  keep = keepView
  // Not a new entry in the history: "back" would join again.
  location.replace(withoutSession(location.hash))
}
/** Whether the view of the session stays after leaving. It counts once. */
export function keepsView() {
  const now = keep
  keep = false
  return now
}

/** Takes part until the returned function is called. */
export function startSession<L>(shared: Shared<L>): () => void {
  const { room } = shared
  const client = newClient()
  let stopped = false
  let joined = false
  let busy = Promise.resolve() // one question after the other
  let timer: ReturnType<typeof setTimeout> | undefined
  let seq = 0
  let sent = '' // what the others know of this window
  let remote: L | null = null // what the one with control shows
  let shown: L | null = null // what of it was shown here last
  let own = '' // what that looked like here. Anything else was done in this window
  let touched = false // by this person, since then
  let showing = false
  let called = 0
  let withdrawn = false // does not ask for control any more
  const known: Record<string, string | null> = {}

  /** Panels also change something by themselves, for example when a signal is selected. Only what a person does counts. */
  const touch = (e: Event) => { if (!inBar(e) && !pointsOut(e) && (e.type !== 'pointermove' || (e as PointerEvent).buttons)) touched = true }
  const inBar = (e: Event) => !!(e.target as Element | null)?.closest?.('.live-bar, .live-question')
  const TOUCHES = ['pointerdown', 'pointermove', 'wheel', 'keydown', 'drop']

  function check() {
    if (showing || !shown || leads() || !useLive.getState().following) return
    const now = shared.text(shared.now())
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
      shared.begin?.()
      useLive.setState({ before: { room, look: shared.now() } })
      useLayout.setState({ notice: null, toast: null }) // about the own view, for example that a display was opened
    }
    const look = remote
    showing = true
    const problem = await shared.show(look, shown, () => stopped).finally(() => { showing = false })
    if (stopped) return
    if (problem) useLayout.setState({ notice: problem })
    shown = look
    touched = false
    own = shared.text(shared.now())
  }

  /** Who has come, who has left and who has control now. */
  function tell(answer: LiveAnswer, { people, leader, room: before }: Before) {
    if (!before) return
    const asks = people.find((p) => p.client === client)?.asks // until now
    const names = (list: { client: string; name: string }[]) => [...new Set(list.filter((p) => p.client !== client).map((p) => p.name))]
    const [was, is] = [names(people), names(answer.people)]
    const came = is.filter((x) => !was.includes(x)), left = was.filter((x) => !is.includes(x))
    if (answer.leader && answer.leader !== leader) toast(answer.leader === client ? 'You have control now' : `${answer.people.find((p) => p.client === answer.leader)?.name} has control now`)
    else if (asks && !withdrawn && answer.leader && !answer.people.find((p) => p.client === client)?.asks) toast(`${answer.people.find((p) => p.client === answer.leader)?.name} keeps control for now`)
    else if (came.length) toast(`${came.join(', ')} ${came.length > 1 ? 'have' : 'has'} joined`)
    else if (left.length) toast(`${left.join(', ')} ${left.length > 1 ? 'have' : 'has'} left`)
  }

  async function receive(answer: LiveAnswer) {
    if (stopped) return
    const led = leads()
    const last = useLive.getState()
    const { people, following, room: before } = last
    const mine = answer.leader === client
    seq = answer.seq
    if (answer.state && !mine) remote = shared.parse(answer.state) ?? remote
    if (led && !mine) shared.own?.(false)
    // Who follows sees it already, and who has just come too.
    const asked = answer.called !== called && before !== null && !mine && !following
    called = answer.called
    useLive.setState({ room, client, leader: answer.leader, people: answer.people, connected: true, called: !mine && !following && (asked || last.called), ...((mine || led) && { following: true }) })
    if (mine && !led) { shown = null; if (before) shared.own?.(true) }
    if (asked) toast(`${nameOf(answer.leader) ?? 'A participant'} invites you to the shared view`)
    // Who follows sees the mark itself. Somebody else can be anywhere.
    const marked = following ? undefined : answer.people.find((p) => p.client !== client && p.mark && JSON.stringify(p.mark) !== JSON.stringify(people.find((x) => x.client === p.client)?.mark))
    if (marked && shared.marks) toast(`${marked.name} shows ${shared.marks.name(marked.mark!)}`)
    for (const [name, stamp] of Object.entries(answer.changes)) {
      const old = known[name] ?? null
      known[name] = stamp
      // Who joins could have opened the page long ago.
      if (stamp !== old && (old !== null || !mine)) await Promise.resolve(shared.changed[name]?.()).catch(() => { known[name] = null }) // tried again with the next answer
    }
    if (!stopped) await show()
    if (!stopped) tell(answer, last)
  }

  /** Returns whether to go on asking. */
  function failed(error: unknown): boolean {
    if (stopped) return false
    if (!(error instanceof ApiError)) { console.error(error); return true }
    if (joined && (error.status === 0 || error.status >= 500)) { useLive.setState({ connected: false }); return true }
    if (joined && error.status === 409) { toast(error.message); return true } // somebody else was faster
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
    const look = shared.now()
    const answer = await api.joinLive(room, client, look)
    joined = true
    sent = JSON.stringify(look)
    await receive(answer)
  }

  async function ask() {
    check()
    const look = leads() ? shared.now() : null
    const text = look && JSON.stringify(look)
    const news = text !== null && text !== sent
    try {
      const answer = await api.syncLive(room, { client, known: seq, following: useLive.getState().following, pointer: shared.pointer(), mark: useLive.getState().mark, ...(news && { state: look }) })
      if (news) sent = text
      await receive(answer)
    } catch (error) {
      if (!news || !(error instanceof ApiError) || error.status !== 413) throw error
      sent = text // not again and again
      useLayout.setState({ notice: 'This view is too large for the others, so they do not see it. Remove some signals.' })
    }
  }

  async function lead() {
    const look = shared.now()
    withdrawn = false
    const answer = await api.leadLive(room, client, look)
    if (answer.leader === client) sent = JSON.stringify(look)
    await receive(answer)
  }

  /** Alt+click in the graph or its legend: “look here”. It selects nothing and moves nothing. */
  const pointsOut = (e: Event) => !!shared.marks && 'altKey' in e && !!e.altKey && e.type !== 'keydown' && !!(e.target as Element | null)?.closest?.(shared.marks.on)
  let marking: ReturnType<typeof setTimeout> | undefined
  function pointOut(e: Event) {
    if (!pointsOut(e)) return
    e.preventDefault()
    e.stopPropagation()
    const mark = e.type === 'click' ? shared.pointer() : null
    if (!mark) return
    useLive.setState({ mark })
    clearTimeout(marking)
    marking = setTimeout(() => useLive.setState({ mark: null }), MARKED)
    next(ask) // at once
  }

  const goodbye = () => { if (joined) void api.leaveLive(room, client).catch(() => {}) } // else the server notices it after a while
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
    stops.push(...shared.watch(changed))
    next(join)
  })
  const mine: Running = {
    lead: () => next(lead),
    do: (what) => next(async () => receive(await what(room, client))),
    withdraw: () => next(async () => { withdrawn = true; await receive(await api.stopAskingLive(room, client)) }),
    stay: () => useLive.setState({ called: false }),
    follow: () => {
      own = shared.text(shared.now()) // what was done alone is over
      touched = false
      shown = null
      useLive.setState({ following: true, called: false })
      next(async () => { await show(); await ask() })
    },
  }
  running = mine
  return () => {
    stopped = true
    if (running === mine) running = null
    clearTimeout(timer)
    clearTimeout(checking)
    clearTimeout(marking)
    stops.forEach((stop) => stop())
    void busy.then(goodbye) // else a question that is still on its way would join again
    const { before } = useLive.getState()
    useLive.setState({ ...useLive.getInitialState(), before })
  }
}
