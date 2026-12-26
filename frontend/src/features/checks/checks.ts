import type { CheckItem, CheckResult, EventQuery, FindingKind, Group, NamedSearch, NamedSignal } from '../../api/types'
import { formatCount, formatLength, formatSeconds } from '../../shared/format'
import { KINDS } from '../analysis/bus'
import { type Draft, OPERATORS, toQuery, typedValue } from '../analysis/events'
import { signalsOf } from '../workspace/compare'
import { capture } from '../workspace/display'
import type { Panels } from '../workspace/panels'
import { useWorkspace } from '../workspace/store'

const plural = (n: number, one: string) => `${formatCount(n)} ${one}${n === 1 ? '' : 's'}`

function countOf({ items }: Pick<CheckResult, 'items'>): { known: number; findings: number; events: number } {
  let [known, findings, events] = [0, 0, 0]
  for (const item of items) {
    if (item.kind === 'bus') for (const n of Object.values(item.counts)) findings += n
    if (item.kind === 'search') events += item.total ?? 0
    if (item.kind === 'cases') known += item.found.length
  }
  return { known, findings, events }
}

/** Whether there is something to look at. */
export const foundSomething = (result: Pick<CheckResult, 'items'>) => Object.values(countOf(result)).some((n) => n > 0)

/** What was found, for the list of files. It is no verdict: nearly every recording has findings, for example from messages that nobody uses. */
export function summary(result: Pick<CheckResult, 'items'>): string {
  const { items } = result
  const { known, findings, events } = countOf(result)
  const found = [known && plural(known, 'known problem'), findings && plural(findings, 'finding'), events && plural(events, 'event')].filter(Boolean).join(', ')
  return found || (items.some((x) => !x.problem) ? 'Nothing found' : 'Not checked')
}

/** What one check has found, in words. */
export function outcome(item: CheckItem): string {
  if (item.problem) return item.problem
  if (item.kind === 'job') return ''
  if (item.kind === 'cases') {
    const lost = item.unchecked ? `. ${plural(item.unchecked, 'case')} could not be searched, because signals are missing` : ''
    return `${item.found.length ? 'The pattern of these solved cases is here. Please check whether the cause is the same' : 'No pattern of a solved case is here'}${lost}`
  }
  if (item.kind === 'bus') {
    const found = Object.entries(item.counts).map(([kind, n]) => `${KINDS[kind as FindingKind]}: ${formatCount(n)}`)
    return found.join(', ') || 'Nothing found'
  }
  const { total = 0, total_ns = 0, first_ns, signals = [], more = 0, checked = 0, unchecked = 0 } = item
  const lost = unchecked ? `. ${formatCount(unchecked)} of ${plural(checked, 'signal')} could not be checked` : ''
  if (!total) return `Never happens${lost}`
  const names = signals.length ? `: ${signals.join(', ')}${more ? ` and ${formatCount(more)} more` : ''}` : ''
  return `${howOften({ total, total_ns, first_ns: first_ns ?? 0 })}${names}${lost}`
}

export const howOften = ({ total, total_ns, first_ns }: { total: number; total_ns: number; first_ns: number }) =>
  `Happens ${plural(total, 'time')}${total_ns ? `, ${formatLength(total_ns)} in total` : ''}, first at ${formatSeconds(first_ns, 3)} s`

export const describeSearch = ({ conditions, match, min_duration_ns }: Omit<NamedSearch, 'computed'>) =>
  conditions.map(({ signal, pattern, operator, value, text }) => {
    const name = pattern ? `any ${pattern}` : signal!.name
    return operator === 'invalid' ? `${name} is invalid` : `${name} ${OPERATORS[operator]} ${text ?? value}`
  }).join(match === 'all' ? ' and ' : ' or ')
  + (min_duration_ns ? ` for at least ${formatLength(min_duration_ns)}` : '')

/** The search in the form with the names of its signals, and with the computed signals that it needs. Or what is still missing. */
export function toCheck(draft: Draft, groups: Group[]): NamedSearch | string {
  const query: EventQuery | string = toQuery(draft)
  if (typeof query === 'string') return query
  const byId = signalsOf(groups)
  const conditions: NamedSearch['conditions'] = []
  for (const { signal_id, ...compared } of query.conditions) {
    if (!signal_id) {
      conditions.push(compared)
      continue
    }
    const found = byId.get(signal_id)
    if (!found) return 'A signal of this search is no longer there.'
    const signal: NamedSignal = { name: found.signal.name, group: found.group.name, source: found.group.source }
    conditions.push({ signal, ...compared })
  }
  const { computed } = capture({ ...useWorkspace.getState(), panes: [] }, groups, [], query.conditions.flatMap((c) => c.signal_id ?? []))
  return { conditions, match: query.match, min_duration_ns: query.min_duration_ns, computed }
}

/** The search of a check in the Events panel, already started. */
export const searchPanels = ({ conditions, match, min_duration_ns }: NamedSearch): Panels => ({
  bottom: 'events',
  events: {
    conditions: conditions.map((c) => ({ signal: c.signal ?? null, pattern: c.pattern, operator: c.operator, value: typedValue(c) })),
    match, least: min_duration_ns ? String(min_duration_ns / 1e9) : '', searched: true,
  },
})
