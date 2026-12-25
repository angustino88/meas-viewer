import { create } from 'zustand'
import type { LivePerson, LivePointer, Room } from '../../api/types'

/** The session that this window takes part in: people work together on a recording, or on the comparison of two databases. */
export interface Live {
  room: Room | null // null: none
  client: string // of this window
  leader: string | null // client of the one with control
  people: LivePerson[]
  following: boolean // false: works alone
  connected: boolean
  called: boolean // the one with control asks this person to look, who works alone
  mark: LivePointer | null // what this person shows the others
  before: { room: Room; look: unknown } | null // the own view, since that of somebody else was shown
}
const none: Live = { room: null, client: '', leader: null, people: [], following: true, connected: true, called: false, mark: null, before: null }

export const useLive = create<Live>()(() => none)
export const resetLive = () => useLive.setState(none)

export const leads = ({ room, leader, client }: Live = useLive.getState()) => room !== null && leader === client

/** The graph shows the view of somebody else, which must not replace the one that is remembered for this user. */
export const isGuest = () => { const s = useLive.getState(); return s.room !== null && s.before !== null && !leads(s) }

/** This window does what the one with control does. */
export const isLed = (s: Live = useLive.getState()) => s.room !== null && s.before !== null && s.following && !leads(s)

/** Whether the pointers of the others are drawn. Everyone decides that alone, for all sessions. */
const HIDDEN = 'hide-pointers'
const hidden = () => { try { return localStorage.getItem(HIDDEN) === 'yes' } catch { return false /* storage not available */ } }
export const usePointers = create<{ shown: boolean }>()(() => ({ shown: !hidden() }))
export function showPointers(shown: boolean) {
  usePointers.setState({ shown })
  try { localStorage.setItem(HIDDEN, shown ? 'no' : 'yes') } catch { /* only until the page is loaded again */ }
}

/** Whose pointer helps the others: of the one with control, and of those who see the same. More would only be in the way. */
export const points = (p: LivePerson, { client, leader }: Pick<Live, 'client' | 'leader'>) => p.client !== client && (p.client === leader || p.following)

export const liveAddress = (id: string) => `#/m/${id}/live`
/** The same page without the session. */
export function withoutSession(hash: string): string {
  if (!hash.startsWith('#/databases?')) return hash.replace(/\/live$/, '')
  const q = new URLSearchParams(hash.slice(hash.indexOf('?') + 1))
  q.delete('session')
  return `#/databases?${q}`
}
