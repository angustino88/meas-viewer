import type { Group } from '../../api/types'
import { formatCount } from '../../shared/format'
import type { Searched } from '../../shared/search'
import { type Found, usable } from './compare'

/** A signal in the list. `section` and `where` are the ID and the name of what it stands below. */
export interface Item extends Found { type: 'signal'; section: string; where: string }
/** What stands below one heading. All computed signals share one, although each has its own time axis. So do those of the diagnostics of one ECU. */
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
    items: from.flatMap((group) => group.signals.map((signal): Item => ({ type: 'signal', signal, group, section: id, where: `${source} ${name}${group.kind === 'uds' ? ` ${group.name}` : ''}` }))),
  })
  const computed = groups.filter((g) => g.kind === 'computed')
  const read = new Map<string, Group[]>()
  for (const g of groups) if (g.kind === 'uds') read.set(g.source, [...(read.get(g.source) ?? []), g])
  const sections = groups.filter((g) => g.kind !== 'computed' && g.kind !== 'uds').map((g) => section(g.id, g.name, g.source, `${g.name}\n${formatCount(g.sample_count)} samples`, [g]))
  if (computed.some((g) => g.signals.length)) sections.unshift(section('computed', 'Computed signals', '', 'Calculated from other signals', computed))
  for (const [source, from] of read) sections.push(section(`uds:${source}`, 'Diagnostics', source, `Read from the ECU ${source}, by a tester`, from))
  const all = sections.flatMap((s) => s.items)
  const listing = { sections, all, usable: all.filter((x) => usable(x.signal, x.group)) }
  known.set(groups, listing)
  return listing
}

export const readItem = ({ signal: { name, unit, comment, origin }, where }: Item): Searched => ({ name, context: `${where} ${unit}`, comment: origin ? `${comment} ${origin}` : comment })

/** Some of the longest texts in the list, whose width is that of the list. Which of them is the widest depends on the letters. */
export function longest(rows: Row[], most = 20): string[] {
  const texts = (r: Row) => (r.type === 'section' ? [r.section.name, r.section.source] : [r.signal.name, r.signal.unit])
  const lengthOf = (r: Row) => texts(r).reduce((n, x) => n + x.length, 0)
  let max = 0
  for (const r of rows) max = Math.max(max, lengthOf(r))
  const found: string[] = []
  for (const r of rows) if (lengthOf(r) >= max * 0.9 && found.push(texts(r).join(' ')) === most) break
  return found
}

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
