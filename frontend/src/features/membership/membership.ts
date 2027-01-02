import type { Membership, UserRole } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { MOST_SIGNALS } from '../workspace/store'

export const ROLES: Record<UserRole, string> = { visitor: 'Visitor', member: 'Member', admin: 'Administrator' }
export const LIMIT = { visitor: 'visitor_bytes', member: 'member_bytes', admin: 'admin_bytes' } as const satisfies Record<UserRole, keyof Membership>
/** A limit is a round number. */
export const space = (bytes: number) => formatBytes(bytes).replace('.0 ', ' ')
type Limits = Pick<Membership, 'visitor_bytes' | 'member_bytes' | 'admin_bytes' | 'visitor_signals'>

/** Why the window was opened: what somebody has just tried. */
export type Why = 'signals' | 'share' | 'keep' | 'workspaces' | 'keys'
export const whyText = (why: Why, { visitor_signals: n }: Pick<Membership, 'visitor_signals'>): string => ({
  signals: `As a visitor you can see ${n} ${n === 1 ? 'signal' : 'signals'} at once in the graph. Choose fewer, remove others, or become a member.`,
  share: 'Only members can share workspaces and recordings.',
  keep: 'Only members can keep recordings with a pin. The others are deleted when nobody opens them for some time.',
  workspaces: 'Only members can have more than one workspace.',
  keys: 'Only members can make access keys, with which programs upload recordings.',
}[why])

export const signalsOf = (role: UserRole, limits: Pick<Membership, 'visitor_signals'>) => (role === 'visitor' ? limits.visitor_signals : MOST_SIGNALS)

/** The same as in README.md and in services/roles.py. true and false are drawn as a check mark and a dash. */
export type Value = string | boolean
export const rights = (limits: Limits): [what: string, visitor: Value, member: Value][] => [
  ['Signals at once in the graph', String(limits.visitor_signals), String(MOST_SIGNALS)],
  ['Own workspaces', '1', 'Up to 100'],
  ['Upload, analyze, compare and export recordings', true, true],
  ['Work in workspaces that others share', true, true],
  ['Share workspaces and recordings with others', false, true],
  ['Keep recordings with a pin', false, true],
  ['Access keys, with which programs upload recordings', false, true],
  ['Suggestions of the AI, and questions to the assistant', false, true],
]

/** What a visitor gets more, in a few words. */
export const gains = (limits: Limits): string[] => [
  `${space(limits.member_bytes)} instead of ${space(limits.visitor_bytes)}`,
  `${MOST_SIGNALS} signals at once instead of ${limits.visitor_signals}`,
  'share workspaces and recordings',
  'keep recordings',
]

/** An answer that the person has not read yet, as long as it still holds. */
export function newAnswer({ role, request }: Pick<Membership, 'role' | 'request'>): 'approved' | 'declined' | null {
  if (!request?.unseen || request.state === 'waiting') return null
  return (request.state === 'approved') === (role !== 'visitor') ? request.state : null
}
