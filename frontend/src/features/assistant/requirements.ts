import type { KnowledgeEntry, RequirementCheck } from '../../api/types'
import { formatCount, formatSeconds } from '../../shared/format'
import type { IconName } from '../../shared/ui'

/** What the check of a requirement means, always with the word */
export const STATES: Record<RequirementCheck['state'], string> = { met: 'Met', not_met: 'Not met', untested: 'Not tested', unknown: 'Cannot be checked' }
export const STATE_ICONS: Record<RequirementCheck['state'], IconName> = { met: 'check', not_met: 'close', untested: 'question', unknown: 'question' }

const times = (n: number) => (n === 1 ? 'once' : `${n} times`)

export function requirementSays(x: RequirementCheck): string {
  const s = (ns: number) => `${formatSeconds(ns, ns < 1e9 ? 3 : 1)} s` // a short moment counts too
  const missing = x.unknown_ns > Math.max(x.delay_ns, 1e8) ? ` Not known for ${s(x.unknown_ns)}, because something was not recorded then.` : ''
  if (x.state === 'unknown') return x.why || 'The recording does not have what decides.'
  if (x.state === 'untested') return `${x.short ? 'The situation for it never lasted long enough in this recording.' : 'The situation for it was never in this recording.'}${missing}`
  if (x.state === 'met') return `${x.when ? `It applied ${times(x.applied)}, and was always met.` : 'It was always met in this recording.'}${missing}`
  return `It was not met ${times(x.total)}, for ${s(x.different_ns)} in total.${missing}`
}

/** What the assistant does with those that nobody has approved */
export function leftOut({ rejected = 0, drafts = 0 }: { rejected?: number; drafts?: number }): string {
  const some = (n: number, one: string, more: string) => `${formatCount(n)} ${n === 1 ? one : more}`
  return [
    rejected && `${some(rejected, 'is rejected: the assistant leaves it out', 'are rejected: the assistant leaves them out')}, unless a question names the ID.`,
    drafts && `${some(drafts, 'is a draft', 'are drafts')}: for the assistant, approved ones come first.`,
  ].filter(Boolean).join(' ')
}

/** Why a person should look at the status of the requirements in a file. Until then, the assistant uses them */
export function statusProblem({ details: { status }, outdated }: Pick<KnowledgeEntry, 'details' | 'outdated'>): string | null {
  if (!status || outdated) return null
  if (status.unknown) return `Meadas does not know what ${status.unknown === 1 ? 'one value' : `${formatCount(status.unknown)} values`} of “${status.column}” ${status.unknown === 1 ? 'means' : 'mean'}. The assistant uses these requirements like approved ones.`
  if (status.proposed) return `“${status.proposed}” could be the status of these requirements. Until somebody has said it, the assistant uses all of them, also rejected ones.`
  return null
}

/** How much time the requirement leaves */
export const allowed = (x: RequirementCheck) => (!x.delay_ns ? '' : x.when ? `, after ${formatSeconds(x.delay_ns, 2)} s at the latest` : `, or untrue for ${formatSeconds(x.delay_ns, 2)} s at most`)

/** Those that are not met first, because they matter most */
const ORDER: RequirementCheck['state'][] = ['not_met', 'unknown', 'untested', 'met']
export const inOrder = (all: RequirementCheck[]) => [...all].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state))
