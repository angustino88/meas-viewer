import type { EventSearch, Group, PatternChoice } from '../../api/types'
import { type Draft, newCondition, useEvents } from '../analysis/events'
import { toCheck } from '../checks/checks'
import { signalsOf } from '../workspace/compare'

/** A search of the assistant as it stands in the panel Events. */
export function draftOf({ conditions, match, least_ns }: EventSearch, groups: Group[]): Draft {
  const known = signalsOf(groups)
  return {
    conditions: conditions.map(({ signal, operator, value }) => ({ ...newCondition(known.get(signal)?.signal ?? null), operator, value: operator === 'invalid' ? '' : String(value) })),
    match, least: least_ns ? String(least_ns / 1e9) : '',
  }
}

/** The search that stands in the panel Events, if it is complete. */
export function patternOfEvents(groups: Group[]): PatternChoice[] {
  const pattern = toCheck(useEvents.getState().draft, groups)
  return typeof pattern === 'string' ? [] : [{ why: 'The search in the panel Events', pattern }]
}
