import type { Attachment, BetterDatabase, Database, DatabaseBus, DatabaseOnChannel, SuggestedDatabase } from '../../api/types'
import { busOf, CAN, channelName } from '../../shared/buses'

const messages = (n: number) => `${n} message${n === 1 ? '' : 's'}`

export const DATABASES = ['dbc', 'arxml', 'kcd', 'sym']
/** What an input for files accepts. Only an ARXML file can describe other buses than CAN. */
export const ACCEPT_DATABASES = DATABASES.map((x) => `.${x}`).join(',')

export interface BusChoice extends DatabaseBus { bus: number; label: string }

/** Everything that one can choose of the files: each bus of an ARXML or KCD file, and a DBC or SYM file as a whole. */
export const busesOf = (databases: Database[]): BusChoice[] => databases.flatMap(({ id, filename, message_count, clusters }) => {
  if (!clusters.length) return [{ id, cluster: '', bus: CAN, label: `${filename} (${messages(message_count)})` }]
  return clusters.map((c) => ({ id, cluster: c.name, bus: c.bus, label: `${filename}: ${c.name} (${messages(c.messages)})` }))
})

/** With how many identifiers of the channel each file knows, the best ones first. `channel` null: of the channel where it fits best. */
export function byFit(channel: number | null, channels: number[], databases: Database[], fits: DatabaseOnChannel[] | undefined): BusChoice[] {
  const all = busesOf(databases).filter((c) => (channel === null ? channels.some((x) => busOf(x) === c.bus) : c.bus === busOf(channel)))
  if (!fits) return all // not known yet
  const best = (c: BusChoice) => fits
    .filter((f) => f.database_id === c.id && f.cluster === c.cluster && (channel === null || f.channel === channel))
    .reduce<DatabaseOnChannel | null>((a, b) => (a && a.known >= b.known ? a : b), null)
  return all
    .map((c) => ({ c, fit: best(c) }))
    .sort((a, b) => (b.fit?.known ?? 0) - (a.fit?.known ?? 0))
    .map(({ c, fit }) => ({ ...c, label: `${c.label.replace(/ \([^(]*\)$/, '')} – ${fit ? `${channel === null ? `${channelName(fit.channel)}, ` : ''}${fit.known} of ${fit.identifiers} IDs` : 'no ID fits'}` }))
}

const REFUSED = 'refused-databases'
const MOST = 300 // the oldest ones are forgotten
type Place = Pick<DatabaseOnChannel, 'database_id' | 'cluster' | 'channel'>
const placeOf = (id: string, x: Place) => [id, x.channel, x.database_id, x.cluster].join('/')
const refused = (): string[] => {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(REFUSED) ?? '[]')
    return Array.isArray(found) ? found.filter((x) => typeof x === 'string') : []
  } catch { return [] /* damaged, or storage not available */ }
}
/** Files that this person did not want on a channel of a recording are not suggested there again. */
export function refuse(id: string, places: Place[]) {
  const now = places.map((x) => placeOf(id, x))
  try { localStorage.setItem(REFUSED, JSON.stringify([...refused().filter((x) => !now.includes(x)), ...now].slice(-MOST))) } catch { /* storage full or not available */ }
}
export function wanted<T extends Place & { attached?: boolean }>(id: string, suggested: T[]): T[] {
  const no = refused()
  return suggested.filter((x) => !x.attached && !no.includes(placeOf(id, x)))
}

function groupBy<T>(all: T[], key: (x: T) => string): T[][] {
  const groups = new Map<string, T[]>()
  for (const x of all) groups.set(key(x), [...(groups.get(key(x)) ?? []), x])
  return [...groups.values()]
}
/** One entry for each file, with all channels that it is suggested for. */
export const byFile = (suggested: SuggestedDatabase[]) =>
  groupBy(suggested, (x) => JSON.stringify([x.database_id, x.cluster, x.same.map((s) => [s.database_id, s.cluster])]))

export interface Replacement { old: Attachment; places: BetterDatabase[]; more: number; corrected: number }
/** One entry for each new version, also when the old one is on several channels. */
export const byVersion = (better: BetterDatabase[], attachments: Attachment[]): Replacement[] => {
  const found = better.flatMap((x) => { const old = attachments.find((a) => a.id === x.attachment_id); return old ? [{ x, old }] : [] })
  return groupBy(found, ({ x, old }) => `${old.database_id}/${x.database_id}`).map((all) => ({
    old: all[0]!.old,
    places: all.map(({ x }) => x),
    more: Math.max(...all.map(({ x }) => x.more)),
    corrected: Math.max(...all.map(({ x }) => x.corrected)),
  }))
}

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
/** Why another version of an attached file is suggested. */
export function reasonFor({ more, corrected }: Pick<BetterDatabase, 'more' | 'corrected'>): string {
  const reasons = [more && `knows ${count(more, 'more ID')}`, corrected && `has the right length or cycle time for ${count(corrected, 'more message')}`].filter(Boolean)
  return reasons.length ? `fits better: it ${reasons.join(', and ')}.` : 'is newer and matches equally well. Compare both files first.'
}
