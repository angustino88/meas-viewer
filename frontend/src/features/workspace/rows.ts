import type { Group } from '../../api/types'
import { formatCount } from '../../shared/format'
import type { Searched } from '../../shared/search'
import { type Found, usable } from './compare'

/** A signal in the list. `section` and `where` are the ID and the name of what it stands below. */
export interface Item extends Found { type: 'signal'; section: string; where: string }
/** What stands below one heading. All computed signals share one, although each has its own time axis. */
export interface Section { id: string; name: string; source: string; title: string; items: Item[] }
export type Row = { type: 'section'; section: Section; open: boolean } | Item
/** The signals of a recording, ready to be listed and searched. */
export interface Listing { sections: Section[]; all: Item[]; usable: Item[] }

const OPEN = 12 // with more groups than this, they are closed at first
const known = new WeakMap<Group[], Listing>()

/** Only made once for each recording, because it can have 500,000 signals. */
export function listingOf(groups: Group[]): Listing {
  const old = known.get(groups)
  if (old) return old
  const section = (id: string, name: string, source: string, title: string, from: Group[]): Section => ({
    id, name, source, title,
    items: from.flatMap((group) => group.signals.map((signal): Item => ({ type: 'signal', signal, group, section: id, where: `${source} ${name}` }))),
  })
  const computed = groups.filter((g) => g.kind === 'computed')
  const sections = groups.filter((g) => g.kind !== 'computed').map((g) => section(g.id, g.name, g.source, `${g.name}\n${formatCount(g.sample_count)} samples`, [g]))
  if (computed.some((g) => g.signals.length)) sections.unshift(section('computed', 'Computed signals', '', 'Calculated from other signals', computed))
  const all = sections.flatMap((s) => s.items)
  const listing = { sections, all, usable: all.filter((x) => usable(x.signal, x.group)) }
  known.set(groups, listing)
  return listing
}

export const readItem = ({ signal: { name, unit, comment }, where }: Item): Searched => ({ name, context: `${where} ${unit}`, comment })

/** The rows of the signal list. `hits` are in the order of the list; null: nothing is searched. A search opens every group in which it finds something. */
export function toRows(sections: Section[], hits: Item[] | null, toggled: Set<string>): Row[] {
  const openByDefault = sections.length <= OPEN
  const rows: Row[] = []
  let at = 0
  for (const section of sections) {
    let items = section.items
    if (hits) {
      const from = at
      while (hits[at]?.section === section.id) at++
      if (at === from) continue
      items = hits.slice(from, at)
    }
    const open = !!hits || (section.id === 'computed' || openByDefault) !== toggled.has(section.id)
    rows.push({ type: 'section', section: { ...section, items }, open })
    // One by one: a group can have more signals than a function call can have arguments.
    if (open) for (const item of items) rows.push(item)
  }
  return rows
}
