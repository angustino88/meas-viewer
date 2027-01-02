import type { MyTeam, TeamProxy, UserRole } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { MOST_SIGNALS } from '../workspace/store'

export const ROLES: Record<UserRole, string> = { visitor: 'Visitor', member: 'Member', admin: 'Administrator' }
export const TEAM_ROLES = { manager: 'Manager', member: 'Member' } as const
/** A limit is a round number. */
export const space = (bytes: number) => formatBytes(bytes).replace('.0 ', ' ')
type Limits = Pick<MyTeam, 'person_bytes' | 'team_bytes' | 'visitor_signals'>

/** Why the window was opened: what somebody has just tried. */
export type Why = 'signals' | 'share' | 'keep' | 'workspaces' | 'keys'
export const whyText = (why: Why, { visitor_signals: n }: Pick<MyTeam, 'visitor_signals'>): string => ({
  signals: `Without a team, a graph can show up to ${n} ${n === 1 ? 'signal' : 'signals'}. Select fewer signals, remove some from the graph, or join a team.`,
  share: 'Sharing workspaces and recordings requires a team.',
  keep: 'Keeping recordings permanently requires a team. Other recordings are deleted after a period without use.',
  workspaces: 'New workspaces belong to a team. Join or create a team first.',
  keys: 'Access keys for automatic uploads require a team.',
}[why])

/** The same as in README.md and in services/roles.py. true and false are drawn as a check mark and a dash. */
export type Value = string | boolean
export const rights = (limits: Limits): [what: string, visitor: Value, member: Value][] => [
  ['Storage in My workspace', space(limits.person_bytes), space(limits.person_bytes)],
  ['Signals per graph', String(limits.visitor_signals), String(MOST_SIGNALS)],
  ['Upload, analyze, compare and export recordings', true, true],
  ['Work in shared workspaces', true, true],
  ['Team workspaces and team storage', false, true],
  ['Share workspaces and recordings', false, true],
  ['Keep recordings permanently', false, true],
  ['Access keys for automatic uploads', false, true],
  ['AI suggestions and AI Assistant', false, true],
]

/** What somebody gets in a team, in a few words. */
export const gains = (limits: Limits): string[] => [
  'shared workspaces',
  `${MOST_SIGNALS} signals per graph instead of ${limits.visitor_signals}`,
  'permanent recordings',
  'AI Assistant',
]

/** An answer that the person has not read yet, as long as it still holds. */
export function newAnswer({ team, request }: Pick<MyTeam, 'team' | 'request'>): 'approved' | 'declined' | null {
  if (!request?.unseen || request.state === 'waiting') return null
  return request.state === 'declined' || team?.name === request.team ? request.state : null
}

/** “25 Jan 2027”. For days, which are those of UTC, and for moments */
export const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium', ...(text.length === 10 && { timeZone: 'UTC' }) })
export const today = () => new Date().toISOString().slice(0, 10)

/** “from 25 Jan 2027 to 5 Feb 2027”, “until 5 Feb 2027” when it has begun, or “now” without an end */
export function period({ first_day, last_day }: Pick<TeamProxy, 'first_day' | 'last_day'>, now = today()): string {
  const until = last_day && date(last_day)
  if (first_day > now) return `from ${date(first_day)}${until ? ` to ${until}` : ''}`
  return until ? `until ${until}` : 'now'
}

/** “Ann Example”, “Ann and Bob”, “Ann, Bob and Carla” */
export const list = (names: string[]) => (names.length < 2 ? names[0] ?? '' : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`)

/** All words of the search have to be in the name, in what the team does, or in the name of a manager. */
export function findTeams<T extends { name: string; about: string; managers: string[] }>(teams: T[], search: string): T[] {
  const words = search.toLowerCase().split(/\s+/)
  return teams.filter((x) => { const text = `${x.name} ${x.about} ${x.managers.join(' ')}`.toLowerCase(); return words.every((w) => text.includes(w)) })
}
