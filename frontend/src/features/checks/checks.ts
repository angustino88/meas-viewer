import type { CheckItem, CheckResult, EventQuery, FindingKind, Group, NamedSignal, Operator, SearchCheck } from '../../api/types'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { KINDS } from '../analysis/bus'
import { type Draft, OPERATORS, toQuery } from '../analysis/events'
import { signalsOf } from '../workspace/compare'
import { capture } from '../workspace/display'
import type { Panels } from '../workspace/panels'
import { useWorkspace } from '../workspace/store'

export type Tone = 'busy' | 'passed' | 'failed' | 'unknown'

/** For the list of files. */
export function summary({ state, items }: CheckResult): { tone: Tone; text: string } {
  const count = items.filter((x) => x.state === state).length
  switch (state) {
    case 'PENDING': return { tone: 'busy', text: 'Checking' }
    case 'PASSED': return { tone: 'passed', text: 'Passed' }
    case 'FAILED': return { tone: 'failed', text: items.length > 1 ? `Failed ${count} of ${items.length}` : 'Failed' }
    case 'UNKNOWN': return { tone: 'unknown', text: 'Not all checked' }
  }
}

const plural = (n: number, one: string) => `${formatCount(n)} ${one}${n === 1 ? '' : 's'}`

/** What one check has found, in words. */
export function outcome(item: CheckItem): string {
  if (item.problem) return item.problem
  if (item.kind === 'job') return ''
  if (item.kind === 'bus') {
    const found = Object.entries(item.counts).map(([kind, n]) => `${KINDS[kind as FindingKind]}: ${formatCount(n)}`)
    return found.join(', ') || 'Nothing found'
  }
  const { total = 0, total_ns = 0, first_ns } = item
  if (!total) return item.must_happen ? 'Never happens, but it must' : 'Never happens'
  return `Happens ${plural(total, 'time')}${total_ns ? `, ${formatLength(total_ns)} in total` : ''}, first at ${formatSeconds(first_ns ?? 0, 3)} s`
}

export const describeSearch = ({ conditions, match, min_duration_ns }: Pick<SearchCheck, 'conditions' | 'match' | 'min_duration_ns'>) =>
  conditions.map(({ signal, operator, value }) => (operator === 'invalid' ? `${signal.name} is invalid` : `${signal.name} ${OPERATORS[operator]} ${value}`)).join(match === 'all' ? ' and ' : ' or ')
  + (min_duration_ns ? ` for at least ${formatLength(min_duration_ns)}` : '')

/** The search in the form with the names of its signals, and with the computed signals that it needs. Or what is still missing. */
export function toCheck(draft: Draft, groups: Group[]): Omit<SearchCheck, 'name' | 'must_happen'> | string {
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
