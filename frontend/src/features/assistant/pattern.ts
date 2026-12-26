import type { Analysis, EventSearch, Group, NamedSearch } from '../../api/types'
import { formatCount } from '../../shared/format'
import { type Draft, newCondition, useEvents } from '../analysis/events'
import { describeSearch, toCheck } from '../checks/checks'
import { signalsOf } from '../workspace/compare'

/** A search that can become the pattern of a case, and where it is from. */
export interface PatternChoice { from: string; pattern: NamedSearch }

/** A search of the assistant as it stands in the panel Events. */
export function draftOf({ conditions, match, least_ns }: EventSearch, groups: Group[]): Draft {
  const known = signalsOf(groups)
  return {
    conditions: conditions.map(({ signal, operator, value }) => ({ ...newCondition(known.get(signal)?.signal ?? null), operator, value: operator === 'invalid' ? '' : String(value) })),
    match, least: least_ns ? String(least_ns / 1e9) : '',
  }
}

/** Without those that say the same, or that miss something. */
function usable(found: { from: string; draft: Draft }[], groups: Group[]): PatternChoice[] {
  const choices = new Map<string, PatternChoice>()
  for (const { from, draft } of found) {
    const pattern = toCheck(draft, groups)
    if (typeof pattern !== 'string' && !choices.has(describeSearch(pattern))) choices.set(describeSearch(pattern), { from, pattern })
  }
  return [...choices.values()]
}

/** What a cause relies on, first its evidence, and then the searches that the assistant proposes. */
export function patternsOf({ steps, result }: Pick<Analysis, 'steps' | 'result'>, cause: number, groups: Group[]): PatternChoice[] {
  const { evidence } = result!.causes[cause]!
  const proven = steps.flatMap(({ id, search }) => (search?.total && evidence.includes(id) ? [{ from: `Step ${id} of the assistant, found ${formatCount(search.total)} time${search.total === 1 ? '' : 's'}`, draft: draftOf(search, groups) }] : []))
  const offered = result!.offers.flatMap((x) => (x.kind === 'events' ? [{ from: 'A search that the assistant proposes', draft: draftOf(x, groups) }] : []))
  return usable([...proven, ...offered], groups)
}

/** The search that stands in the panel Events, if it is complete. */
export const patternOfEvents = (groups: Group[]): PatternChoice[] => usable([{ from: 'The search in the panel Events', draft: useEvents.getState().draft }], groups)
