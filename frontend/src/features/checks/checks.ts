import type { CheckItem, CheckResult, EventQuery, FindingKind, Group, NamedSignal, Operator, SearchCheck } from '../../api/types'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { KINDS } from '../analysis/bus'
import { type Draft, OPERATORS, toQuery } from '../analysis/events'
import { signalsOf } from '../workspace/compare'
import { capture } from '../workspace/display'
import type { Panels } from '../workspace/panels'
import { useWorkspace } from '../workspace/store'

const plural = (n: number, one: string) => `${formatCount(n)} ${one}${n === 1 ? '' : 's'}`

/** What was found, for the list of files. It is no verdict: nearly every recording has findings, for example from messages that nobody uses. */
export function summary({ items }: Pick<CheckResult, 'items'>): string {
  let [findings, events] = [0, 0]
  for (const item of items) {
    if (item.kind === 'bus') for (const n of Object.values(item.counts)) findings += n
    if (item.kind === 'search') events += item.total ?? 0
  }
  const found = [findings && plural(findings, 'finding'), events && plural(events, 'event')].filter(Boolean).join(', ')
  return found || (items.some((x) => !x.problem) ? 'Nothing found' : 'Not checked')
}

/** What one check has found, in words. */
export function outcome(item: CheckItem): string {
  if (item.problem) return item.problem
  if (item.kind === 'job') return ''
  if (item.kind === 'bus') {
    const found = Object.entries(item.counts).map(([kind, n]) => `${KINDS[kind as FindingKind]}: ${formatCount(n)}`)
    return found.join(', ') || 'Nothing found'
  }
  const { total = 0, total_ns = 0, first_ns } = item
  if (!total) return 'Never happens'
  return `Happens ${plural(total, 'time')}${total_ns ? `, ${formatLength(total_ns)} in total` : ''}, first at ${formatSeconds(first_ns ?? 0, 3)} s`
}

export const describeSearch = ({ conditions, match, min_duration_ns }: Pick<SearchCheck, 'conditions' | 'match' | 'min_duration_ns'>) =>
  conditions.map(({ signal, operator, value }) => (operator === 'invalid' ? `${signal.name} is invalid` : `${signal.name} ${OPERATORS[operator]} ${value}`)).join(match === 'all' ? ' and ' : ' or ')
  + (min_duration_ns ? ` for at least ${formatLength(min_duration_ns)}` : '')

/** The search in the form with the names of its signals, and with the computed signals that it needs. Or what is still missing. */
export function toCheck(draft: Draft, groups: Group[]): Omit<SearchCheck, 'name'> | string {
  const query: EventQuery | string = toQuery(draft)
  if (typeof query === 'string') return query
  const byId = signalsOf(groups)
  const conditions: SearchCheck['conditions'] = []
  for (const { signal_id, operator, value } of query.conditions) {
    const found = byId.get(signal_id)
    if (!found) return 'A signal of this search is no longer there.'
    const signal: NamedSignal = { name: found.signal.name, group: found.group.name, source: found.group.source }
    conditions.push({ signal, operator, value })
  }
  const { computed } = capture({ ...useWorkspace.getState(), panes: [] }, groups, [], query.conditions.map((c) => c.signal_id))
  return { conditions, match: query.match, min_duration_ns: query.min_duration_ns, computed }
}

/** The search of a check in the Events panel, already started. */
export const searchPanels = ({ conditions, match, min_duration_ns }: SearchCheck): Panels => ({
  bottom: 'events',
  events: {
    conditions: conditions.map(({ signal, operator, value }) => ({ signal, operator: operator as Operator, value: operator === 'invalid' ? '' : String(value) })),
    match, least: min_duration_ns ? String(min_duration_ns / 1e9) : '', searched: true,
  },
})
