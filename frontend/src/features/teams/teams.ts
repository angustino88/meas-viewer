import type { Bill, CostPart, MyTeam, Team, TeamChange, TeamProxy, UserRole } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { formatMoney, monthName, ONE } from '../../shared/money'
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

export const PARTS: Record<CostPart, string> = { people: 'Subscriptions', ai: 'AI', storage: 'Storage', service: 'Services', correction: 'Correction' }

export interface Decision { id: string; title: string; about: string; state: 'approved' | 'declined'; answer: string; by: string; at: string }
/** All requests that were answered, also those of the development team, the last one first. */
export function decisions({ answered, services, currency }: Pick<Team, 'answered' | 'services' | 'currency'>): Decision[] {
  const people = answered.map((x): Decision => ({ ...x, title: x.name, about: x.amount === null ? 'Team membership' : `Additional AI budget, ${formatMoney(x.amount, currency)}`, by: x.for_ ? `${x.by}, for ${x.for_}` : x.by }))
  const work = services.flatMap((x): Decision[] => (x.state === 'waiting' ? [] : [{ ...x, state: x.state, title: x.text, about: `${x.amount < 0 ? 'Credit' : 'Service'}, ${formatMoney(x.amount, currency)}`, by: x.decided_for ? `${x.decided_by}, for ${x.decided_for}` : x.decided_by ?? '', at: x.decided_at! }]))
  return [...people, ...work].sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
}

const CHANGED: Record<TeamChange['what'], string> = { name: 'Name', cost_center: 'Cost center', ai_way: 'AI token', most: 'Monthly limit', most_ai: 'AI limit per person' }
/** A line of the change history. The server sends limits as amounts, or as nothing without one. */
export function changeText({ what, before, after }: Pick<TeamChange, 'what' | 'before' | 'after'>, currency: string): [what: string, before: string, after: string] {
  const show = (x: string) => (what === 'most' || what === 'most_ai' ? (x ? formatMoney(Number(x), currency) : 'No limit') : x || 'Not selected')
  return [CHANGED[what], show(before), show(after)]
}

/** Where a bill stands */
export function billState(x: Bill, now = today()): string {
  if (x.state === 'charged') return `Charged on ${date(x.charged_at!)}`
  if (x.objections.some((o) => !o.answered_at)) return 'Objection under review'
  return now <= x.object_until ? `Open for objections until ${date(x.object_until)}` : 'Ready to be charged'
}

// A spreadsheet takes a text that begins like this for a formula.
const plain = (text: string) => (/^[=+\-@\t\r]/.test(text) ? `'${text}` : text)
/** Each line of the bills, for the finance department. All amounts are numbers, in the currency of the second last column. */
export const billTable = (bills: Bill[], currency: string): (string | number)[][] => [
  ['Month', 'Team', 'Cost center', 'Item', 'Description', 'Amount', 'Currency', 'Charged on'],
  ...bills.flatMap((x) => x.lines.map((y) => [x.month.slice(0, 7), plain(x.name), plain(x.cost_center), PARTS[y.part], plain(y.text), (y.amount / ONE).toFixed(2), currency, x.charged_at?.slice(0, 10) ?? ''])),
]
export const billName = (x: Pick<Bill, 'month'>) => `Bill for ${monthName(x.month)}`

/** Each day of a month, also those that are still to come: then the chart does not move during the month. */
export function daysOfMonth<T extends { day: string }>(month: string, rows: T[]): { day: string; row: T | null }[] {
  const found = new Map(rows.map((x) => [x.day, x]))
  const count = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).getUTCDate()
  return Array.from({ length: count }, (_, i) => { const day = `${month.slice(0, 8)}${String(i + 1).padStart(2, '0')}`; return { day, row: found.get(day) ?? null } })
}
