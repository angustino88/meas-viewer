import { create } from 'zustand'
import type { LivePerson } from '../../api/types'
import type { Look } from './look'

/** The live session that this window takes part in. */
interface Live {
  recording: string | null // null: none
  client: string // of this window
  leader: string | null // client of the one with control
  people: LivePerson[]
  following: boolean // false: looks around alone
  connected: boolean
  before: { recording: string; look: Look } | null // the own view, since that of somebody else was shown
}
const none: Live = { recording: null, client: '', leader: null, people: [], following: true, connected: true, before: null }

export const useLive = create<Live>()(() => none)
export const resetLive = () => useLive.setState(none)

export const leads = ({ recording, leader, client }: Live = useLive.getState()) => recording !== null && leader === client

/** The graph shows the view of somebody else, which must not replace the one that is remembered for this user. */
export const isGuest = () => { const s = useLive.getState(); return s.recording !== null && s.before !== null && !leads(s) }

export const liveAddress = (id: string) => `#/m/${id}/live`
