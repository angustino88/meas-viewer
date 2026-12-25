import { useEffect } from 'react'
import { create } from 'zustand'
import { queryClient } from '../../api/queryClient'
import type { Importance, LivePointer, PairsByHand } from '../../api/types'
import { type Shared, startSession } from '../live/engine'
import { useLive } from '../live/state'
import { addressOf, readAddress } from './address'
import { LEVELS, type Status, STATUS } from './compare'
import type { NodeFilter } from './nodes'

/** What the comparison of two files shows. It is outside of the page, so that the others in a session can show the same. */
export type Tab = 'changes' | 'bits' | 'all' | 'values' | 'similar'
const TABS: Tab[] = ['changes', 'bits', 'all', 'values', 'similar']
export interface ShownDifferences {
  text: string // of the search
  status: Status | null
  levels: Importance[] // none: all of them
  combined: boolean
  open: boolean // only what nobody has reviewed yet
  talked: boolean // only what has comments
  chosen: string | null
  member: string | null // one message of a repeated change
  tab: Tab
}
const FRESH: ShownDifferences = { text: '', status: null, levels: [], combined: true, open: false, talked: false, chosen: null, member: null, tab: 'changes' }
export const useShown = create<ShownDifferences>()(() => FRESH)
export const resetShown = () => useShown.setState(FRESH)

/** The row of the list on which this person is, by its key for the review. */
export const usePlace = create<{ row: string | null }>()(() => ({ row: null }))

export interface ComparisonLook { shown: ShownDifferences; overview: boolean; node: NodeFilter | null; pairs: PairsByHand }

const query = () => location.hash.slice(location.hash.indexOf('?') + 1)

/** `pairs` are those that count here: without any in the address, this browser remembers some. */
export function lookNow(pairs: PairsByHand): ComparisonLook {
  const { overview, node, pairs: asked } = readAddress(query())
  return { shown: useShown.getState(), overview, node, pairs: asked ?? pairs }
}

const isText = (x: unknown): x is string => typeof x === 'string'
/** Another version of the tool can have sent it. */
export function parseLook(value: unknown): ComparisonLook | null {
  const x = value as Partial<ComparisonLook> | null
  if (!x || typeof x !== 'object' || !x.shown || typeof x.shown !== 'object' || !isText(x.pairs?.joined) || !isText(x.pairs.apart)) return null
  const s = x.shown
  return {
    shown: {
      text: isText(s.text) ? s.text : '',
      status: s.status && Object.hasOwn(STATUS, s.status) ? s.status : null,
      levels: Array.isArray(s.levels) ? LEVELS.filter((l) => s.levels.includes(l)) : [],
      combined: s.combined !== false, open: s.open === true, talked: s.talked === true,
      chosen: isText(s.chosen) ? s.chosen : null, member: isText(s.member) ? s.member : null,
      tab: TABS.includes(s.tab) ? s.tab : 'changes',
    },
    overview: x.overview === true,
    node: x.node && isText(x.node.name) ? { name: x.node.name, role: x.node.role } : null,
    pairs: x.pairs,
  }
}

function show({ shown, overview, node, pairs }: ComparisonLook) {
  const now = readAddress(query())
  const to = addressOf({ ...now, overview, node, pairs })
  if (to !== location.hash) location.replace(to) // "back" shall not go through what others did
  useShown.setState(shown)
}

const NOWHERE: LivePointer = { t: null, y: null, lane: null, signal: null, row: null }
function comparison(id: string, pairs: () => PairsByHand): Shared<ComparisonLook> {
  return {
    room: `comparisons/${id}`,
    now: () => lookNow(pairs()),
    text: (look) => JSON.stringify(look),
    parse: parseLook,
    show: async (look) => { show(look); return null },
    changed: { review: () => queryClient.invalidateQueries({ queryKey: ['database-review'] }) },
    watch: (changed) => {
      addEventListener('hashchange', changed)
      return [useShown.subscribe(changed), () => removeEventListener('hashchange', changed)]
    },
    pointer: () => { const { row } = usePlace.getState(); return row === null ? null : { ...NOWHERE, row } },
  }
}

/** Takes part as long as the address says so. `ready`: both files are there. */
export function useComparisonSession(id: string | null, ready: boolean, pairs: () => PairsByHand) {
  useEffect(() => {
    if (!id || !ready) return
    const stop = startSession(comparison(id, pairs))
    return () => { stop(); void queryClient.invalidateQueries({ queryKey: ['comparisons'] }) }
  }, [id, ready])
  // After leaving, the page stays as it is: whoever leaves goes on with the same files.
  useEffect(() => { if (!id) useLive.setState({ before: null }) }, [id])
}
