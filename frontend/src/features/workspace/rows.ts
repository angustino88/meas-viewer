import type { Group } from '../../api/types'
import { formatCount } from '../../shared/format'
import type { Search } from '../../shared/search'
import type { Found } from './compare'

export type Item = Found & { recording: string | null }
/** What stands below one heading. All computed signals share one, although each has its own time axis. */
export interface Section { id: string; name: string; source: string; title: string; items: Item[] }
export type Row = { type: 'section'; section: Section; open: boolean } | ({ type: 'signal' } & Item)

const OPEN = 12 // with more groups than this, they are closed at first

function toSections(groups: Group[], recording: string | null): Section[] {
  const itemsOf = (group: Group) => group.signals.map((signal) => ({ signal, group, recording }))
  const computed = groups.filter((g) => g.kind === 'computed').flatMap(itemsOf)
  const sections = groups.filter((g) => g.kind !== 'computed').map((group): Section => ({
    id: group.id, name: group.name, source: group.source, title: `${group.name}\n${formatCount(group.sample_count)} samples`, items: itemsOf(group),
  }))
  return computed.length ? [{ id: 'computed', name: 'Computed signals', source: '', title: 'Calculated from other signals', items: computed }, ...sections] : sections
}

/** The rows of the signal list. A search opens every group in which it finds something. */
export function toRows(groups: Group[], recording: string | null, search: Search, toggled: Set<string>): Row[] {
  const sections = toSections(groups, recording)
  const openByDefault = sections.length <= OPEN
  const rows: Row[] = []
  for (const section of sections) {
    const items = search.empty ? section.items : section.items.filter(({ signal: s }) => search.test({ name: s.name, context: `${section.source} ${section.name} ${s.unit}`, comment: s.comment }))
    if (!search.empty && !items.length) continue
    const open = !search.empty || (section.id === 'computed' || openByDefault) !== toggled.has(section.id)
    rows.push({ type: 'section', section: { ...section, items }, open })
    // One by one: a group can have more signals than a function call can have arguments.
    if (open) for (const item of items) rows.push({ type: 'signal', ...item })
  }
  return rows
}
