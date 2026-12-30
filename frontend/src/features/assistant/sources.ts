import type { AnalysisStep, Cause, TimeRange } from '../../api/types'
import type { IconName } from '../../shared/ui'
import { digitsFor, timeTicks } from '../graph/time'

/** Where the assistant has something from. Each has a color, an icon and a word, which are the same everywhere. */
export type Source = 'recording' | 'team' | 'others' | 'code'
export const SOURCES: Record<Source, { label: string; icon: IconName; about: string }> = {
  recording: { label: 'This recording', icon: 'wave', about: 'Measured or calculated in the files that are open' },
  team: { label: 'Knowledge', icon: 'book', about: 'What the team has written down: documents, solved cases, rules, skills and tickets' },
  others: { label: 'Other recordings', icon: 'stack', about: 'Found in other recordings of the workspace' },
  code: { label: 'Source code', icon: 'code', about: 'Read in the software of the control units, or its conditions calculated on this recording' },
}
export const ALL_SOURCES = Object.keys(SOURCES) as Source[]

type Of = Pick<AnalysisStep, 'action' | 'title'>
/** Every other tool of the server looks into this recording */
const TOOLS: Record<string, Source> = {
  use_skill: 'team', search_knowledge: 'team', read_case: 'team', read_ticket: 'team',
  other_recordings: 'others', usual_values: 'others',
  find_in_code: 'code', read_code: 'code', check_logic: 'code', where_set: 'code', who_set: 'code', check_rule: 'code', compare_code: 'code',
}
/** The archive has kept older answers without the tool, but with its title */
const TITLES: Record<string, string> = {
  'Use a skill': 'use_skill', 'Search the knowledge': 'search_knowledge', 'Read a solved case': 'read_case', 'Read the ticket': 'read_ticket',
  'Search other recordings': 'other_recordings', 'Usual values': 'usual_values',
  'Search the code': 'find_in_code', 'Read the code': 'read_code', 'Check the logic': 'check_logic', 'Where it is set': 'where_set', 'Who has set it': 'who_set', 'Check a rule': 'check_rule', 'Compare the versions': 'compare_code',
}
export const sourceOf = ({ action, title }: Of): Source => TOOLS[action || (TITLES[title] ?? '')] ?? 'recording'

/** How many steps have looked into each, without those that nobody has asked */
export function counted(steps: Of[]): { source: Source; count: number }[] {
  return ALL_SOURCES.map((source) => ({ source, count: steps.filter((s) => sourceOf(s) === source).length })).filter((x) => x.count > 0)
}

/** The steps that the answer relies on */
export const reliedOn = (causes: Pick<Cause, 'evidence'>[], advice: { evidence: string[] }[] = []) => new Set([...causes, ...advice].flatMap((x) => x.evidence))

const MOST_ROWS = 6
/** Steps that have found something at a time and that a cause relies on */
export const withTimes = (steps: AnalysisStep[], causes: Pick<Cause, 'evidence'>[]) => {
  const used = reliedOn(causes)
  return steps.filter((s) => used.has(s.id) && s.ranges.length > 0).slice(0, MOST_ROWS)
}

/** The part of the recording in which all of it is, with some room around, and round numbers for its axis. All in ns. */
export function axisOf(ranges: TimeRange[]): { start: number; end: number; ticks: number[]; digits: number } {
  const from = Math.min(...ranges.map((r) => r.start_ns)), to = Math.max(...ranges.map((r) => r.end_ns))
  const room = Math.max((to - from) * 0.12, 5e7)
  const view = { start: Math.max(from - room, 0), end: to + room }
  const { step, ticks } = timeTicks(view, 500)
  return { ...view, ticks, digits: digitsFor(step) }
}
