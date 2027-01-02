import type { AnalysisStep, Cause } from '../../api/types'
import type { IconName } from '../../shared/ui'

/** Where the assistant has something from. Each has a color, an icon and a word, which are the same everywhere. */
export type Source = 'recording' | 'team' | 'others' | 'code' | 'person'
export const SOURCES: Record<Source, { label: string; icon: IconName; about: string }> = {
  recording: { label: 'This recording', icon: 'wave', about: 'Measured or calculated in the files that are open' },
  team: { label: 'Knowledge', icon: 'book', about: 'What the team has written down: documents, solved cases, rules, skills and tickets' },
  others: { label: 'Other recordings', icon: 'stack', about: 'Found in other recordings of the workspace' },
  code: { label: 'Source code', icon: 'code', about: 'Read in the software of the control units, or its conditions calculated on this recording' },
  person: { label: 'Provided by a person', icon: 'comment', about: 'An answer to a clarifying question. It indicates where to search, but is not evidence' },
}
export const ALL_SOURCES = Object.keys(SOURCES) as Source[]

type Of = Pick<AnalysisStep, 'action'>
/** Every other tool of the server looks into this recording */
const TOOLS: Record<string, Source> = {
  ask_user: 'person',
  use_skill: 'team', search_knowledge: 'team', read_case: 'team', read_ticket: 'team', find_requirements: 'team',
  other_recordings: 'others', usual_values: 'others',
  find_in_code: 'code', read_code: 'code', check_logic: 'code', where_set: 'code', who_set: 'code', check_rule: 'code', compare_code: 'code',
}
export const sourceOf = ({ action }: Of): Source => TOOLS[action] ?? 'recording'

/** How many steps have looked into each, without those that nobody has asked */
export function counted(steps: Of[]): { source: Source; count: number }[] {
  return ALL_SOURCES.map((source) => ({ source, count: steps.filter((s) => sourceOf(s) === source).length })).filter((x) => x.count > 0)
}

/** The steps that the answer relies on */
export const reliedOn = (causes: Pick<Cause, 'evidence'>[], advice: { evidence: string[] }[] = []) => new Set([...causes, ...advice].flatMap((x) => x.evidence))

/** Of the requirements in one file, each has its ID. */
export const sourceTitle = (x: { title: string; requirement?: string }) => (x.requirement ? `${x.requirement}, ${x.title}` : x.title)

/** Why there is a step that the AI has not chosen */
export const GIVEN = 'Always checked first'
