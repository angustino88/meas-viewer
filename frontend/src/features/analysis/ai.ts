import { useMutation, useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { api } from '../../api/client'
import type { AiFound, AiInput, AiSuggestion, AiVehicle, By, VehicleRole } from '../../api/types'
import type { Item } from '../workspace/rows'
import { onSetting, readSetting, saveSetting } from '../../shared/settings'
import { type Ask, askedSignals, type Question } from './manySearch'
import { type Draft, ROLES } from './vehicle'
import { KIND_NAMES, type KindName, KINDS, SIDES, valuesOf } from './vehicleInputs'

/** Suggestions of an AI, which only some servers have. All of them are drafts that the user has to check. */
/** `now`: asked again, for how much is used today and because the own token goes with the sign-in */
/** With a limit for this month it is read again, because each question comes closer to it, and a manager can add something. */
export const useAiState = (now = false) => useQuery({
  queryKey: ['ai'], queryFn: api.ai, staleTime: Infinity, refetchOnMount: now ? 'always' : true,
  refetchInterval: (q) => (q.state.data?.month && (q.state.data.month.limit !== null || q.state.data.month.left !== null) ? 60_000 : false),
}).data
export const useAi = () => !!useAiState()?.available

/** The messages and channels that the AI may see, such as "ESP*, CAN 1, -Diag*". Kept, so that a confidential one stays out. */
const saved = () => { const x = readSetting('ai-where'); return { where: typeof x === 'string' ? x : '' } }
export const useAiWhere = create(saved)
onSetting('ai-where', () => useAiWhere.setState(saved()))
export function setAiWhere(where: string) {
  useAiWhere.setState({ where })
  saveSetting('ai-where', where)
}

/** What the AI says about a question. An empty list: it has found nothing. */
export interface Said { found: AiSuggestion[]; listed: number; of: number }

/** Asks once for each recording, with all of its questions. What is known is kept when a later one fails. */
export async function askAi(asks: Ask[], question: Question, onSaid: (said: Record<string, Said>) => void) {
  const wanted = askedSignals(question)
  const { where } = useAiWhere.getState()
  const byRecording = new Map<string, Ask[]>()
  for (const ask of asks) byRecording.set(ask.rows[0]!.id, [...(byRecording.get(ask.rows[0]!.id) ?? []), ask])
  for (const [id, mine] of byRecording) {
    const { suggestions, listed, of } = await api.aiSignals(id, mine.map((ask) => wanted[ask.signal]!), where)
    onSaid(Object.fromEntries(mine.map((ask, i) => [ask.key, { found: suggestions[i] ?? [], listed, of }])))
  }
}

type Named = { name: string; group: string; source: string }
export const sameSignal = (a: Named, b: Named) => a.name === b.name && a.group === b.group && a.source === b.source

/**
 * The suggestions by name and those of the AI together. A likely one stays the first. Those of the AI are never chosen by
 * themselves: they can be wrong and still sound right, and what is confirmed is remembered for later recordings.
 */
export function withAi(ask: Ask, said: Said | undefined): Ask {
  if (!said?.found.length) return ask
  const both = ask.likely ? [...ask.suggestions, ...said.found] : [...said.found, ...ask.suggestions]
  return { ...ask, suggestions: both.filter((x, i) => both.findIndex((y) => sameSignal(x, y)) === i) }
}

/** Who has suggested the signal that was chosen as an answer. */
export function suggestedBy(unaided: Ask | undefined, said: Said | undefined, chosen: Named): By | null {
  const known = unaided?.suggestions.find((x) => sameSignal(x, chosen))
  return known ? (known.people ? 'memory' : 'name') : said?.found.some((x) => sameSignal(x, chosen)) ? 'ai' : null
}

/** Asks for the car, then for what is around it. What the first one finds is kept when the second one fails. */
export async function askInputs(measurementId: string, chosen: Record<string, string>, onFound: (found: AiVehicle) => void) {
  const { where } = useAiWhere.getState()
  const car = await api.aiVehicle(measurementId, 'car', chosen, where)
  onFound(car)
  const around = await api.aiVehicle(measurementId, 'around', { ...car.signals, ...chosen }, where)
  // Those that were chosen for the car are not in the second list, so the two numbers only fit together in pairs.
  const { listed, of } = car.of - car.listed > around.of - around.listed ? car : around
  onFound({ signals: { ...car.signals, ...around.signals }, found: [...car.found, ...around.found], listed, of })
}

/** Finds signals that the user describes in own words. */
export const useDescribed = (measurementId: string) => useMutation({ mutationFn: (text: string) => api.aiFind(measurementId, text.trim().slice(0, 500), useAiWhere.getState().where) })

/** The signals of the list for what the AI has found, the best first. */
export function itemsOf(found: AiFound[], items: Item[]): { item: Item; why: string; alike: number }[] {
  const wanted = new Set(found.map((x) => x.id))
  const byId = new Map<string, Item>()
  for (const item of items) if (wanted.has(item.signal.id) && byId.set(item.signal.id, item).size === wanted.size) break
  return found.flatMap(({ id, why, alike }) => { const item = byId.get(id); return item ? [{ item, why, alike }] : [] })
}

/** What was chosen before always stays. */
export const withInputs = (current: Draft, found: AiVehicle): Draft => ({ ...current, signals: { ...found.signals, ...current.signals } })

/** object.{n}.distance_x as "Other road users: Distance ahead". */
export function labelOf(input: string): string {
  const role = ROLES.find((x) => x.role === (input as VehicleRole))
  if (role) return role.label
  const parts = input.split('.')
  const kind = parts[0] as KindName
  const label = KIND_NAMES.includes(kind) && valuesOf(kind)[parts.at(-1)!]?.label
  if (!label) return input
  const which = parts.length < 3 || parts[1] === '{n}' ? '' : ` ${SIDES[parts[1] as keyof typeof SIDES] ?? parts[1]}`
  return `${KINDS[kind].title}${which && `,${which.toLowerCase()}`}: ${label}`
}
export const signalOf = ({ name, count }: AiInput) => (count > 1 ? `${name}, ${count} signals` : name)

/** Of a recording with very many signals, the AI is only shown those that fit best. */
export const missedOf = ({ listed, of }: { listed: number; of: number }) =>
  (!of ? 'The AI was not asked, because there is no signal that it may see. Check “Look only in”.' : listed < of ? `Meadas compared all ${of.toLocaleString('en')} signals with the requested ones and sent the best ${listed.toLocaleString('en')} matches to the AI. If one is missing, enter its message in “Look only in” and try again.` : null)
