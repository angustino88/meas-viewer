import type { RequirementCheck } from '../../api/types'
import { formatSeconds } from '../../shared/format'

/** What the check of a requirement means, always with the word */
export const STATES: Record<RequirementCheck['state'], string> = { met: 'Met', not_met: 'Not met', untested: 'Not tested', unknown: 'Cannot be checked' }

const times = (n: number) => (n === 1 ? 'once' : `${n} times`)

export function requirementSays(x: RequirementCheck): string {
  const s = (ns: number) => `${formatSeconds(ns, ns < 1e9 ? 3 : 1)} s` // a short moment counts too
  const missing = x.unknown_ns > Math.max(x.delay_ns, 1e8) ? ` Not known for ${s(x.unknown_ns)}, because something was not recorded then.` : ''
  if (x.state === 'unknown') return x.why || 'The recording does not have what decides.'
  if (x.state === 'untested') return `${x.short ? 'The situation for it never lasted long enough in this recording.' : 'The situation for it was never in this recording.'}${missing}`
  if (x.state === 'met') return `${x.when ? `It applied ${times(x.applied)}, and was always met.` : 'It was always met in this recording.'}${missing}`
  return `It was not met ${times(x.total)}, for ${s(x.different_ns)} in total.${missing}`
}

/** How much time the requirement leaves */
export const allowed = (x: RequirementCheck) => (!x.delay_ns ? '' : x.when ? `, after ${formatSeconds(x.delay_ns, 2)} s at the latest` : `, or untrue for ${formatSeconds(x.delay_ns, 2)} s at most`)

/** Those that are not met first, because they matter most */
const ORDER: RequirementCheck['state'][] = ['not_met', 'unknown', 'untested', 'met']
export const inOrder = (all: RequirementCheck[]) => [...all].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state))
