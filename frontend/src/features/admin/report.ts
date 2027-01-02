import type { AiNumbers, AiReport, AiUse, By, FileTimes, FileTimesReport, PeopleDay, PeopleReport, PersonRow, Report, ReportDay, TeamRow, WorkspaceRow } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { openTo } from '../spaces/spaces'
import { ROLES } from '../teams/teams'

const DAY = 86_400_000
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

export const inUse = (report: Report) => report.workspaces.filter((w) => !w.trashed_at)
export const diskPercent = (r: Report) => 100 * (1 - r.disk_free / r.disk_total)

export interface Hint { tone: 'error' | 'warning'; text: string; workspace?: WorkspaceRow; team?: string }
export const UNUSED_DAYS = 60
export const AWAY_DAYS = 90
export const NEARLY_FULL = 0.8

/** What an administrator should look at, the most urgent first. */
export function hints(report: Report, now = Date.now()): Hint[] {
  const result: Hint[] = []
  const used = diskPercent(report)
  if (used > report.disk_warn_percent) {
    const blocked = used > report.disk_block_percent
    result.push({ tone: blocked ? 'error' : 'warning', text: `The disk is ${Math.round(used)}% full${blocked ? ', so new uploads are blocked' : ''}.` })
  }
  for (const p of [...report.teams, ...report.people]) {
    const part = p.quota_bytes ? p.used_bytes / p.quota_bytes : 0
    if (part >= NEARLY_FULL) result.push({ tone: part >= 1 ? 'error' : 'warning', text: `${p.name} uses ${formatBytes(p.used_bytes)} of ${formatBytes(p.quota_bytes)}${part >= 1 ? ' and can no longer upload' : ''}.` })
  }
  const ago = (time: string) => Math.floor((now - Date.parse(time)) / DAY)
  for (const team of report.teams) {
    const managers = report.people.filter((p) => p.team_id === team.id && p.manager)
    const away = Math.min(...managers.map((p) => (p.active ? ago(p.last_login_at) : Infinity)))
    if (away >= AWAY_DAYS) result.push({ tone: 'warning', team: team.id, text: `No manager of ${team.name} ${away === Infinity ? 'can sign in' : `has signed in for ${away} days`}. Consider assigning another manager.` })
  }
  for (const w of inUse(report)) {
    const person = w.team_id ? undefined : report.people.find((p) => p.username === w.owner_username)
    const away = person ? ago(person.last_login_at) : 0
    if (away >= AWAY_DAYS && w.recordings > 0) result.push({ tone: 'warning', workspace: w, text: `${w.owner} has not signed in for ${away} days. You can give the recordings in “${w.name}” to a team.` })
    else if (w.team_id && ago(w.last_used_at) >= UNUSED_DAYS) result.push({ tone: 'warning', workspace: w, text: `“${w.name}” of ${w.owner} was not used for ${ago(w.last_used_at)} days.` })
  }
  if (report.nobody_recordings) result.push({ tone: 'warning', text: `${count(report.nobody_recordings, 'recording')} (${formatBytes(report.nobody_bytes)}) from before sign-in was enabled ${report.nobody_recordings === 1 ? 'has' : 'have'} no owner and cannot be opened. They expire like other recordings unless they are kept.` })
  return result
}

/** The largest ones, and the rest as one. */
export function largest(rows: WorkspaceRow[], n = 8): { rows: WorkspaceRow[]; others: number; othersBytes: number } {
  const sorted = rows.filter((w) => w.size_bytes > 0).sort((a, b) => b.size_bytes - a.size_bytes)
  // One more fits instead of a line "1 other"
  const shown = sorted.length === n + 1 ? sorted : sorted.slice(0, n)
  const rest = sorted.slice(shown.length)
  return { rows: shown, others: rest.length, othersBytes: rest.reduce((sum, w) => sum + w.size_bytes, 0) }
}

export const mostUploads = (rows: WorkspaceRow[], n = 8) => rows.filter((w) => w.uploads > 0).sort((a, b) => b.uploads - a.uploads).slice(0, n)

const utc = (day: string) => Date.parse(`${day}T00:00:00Z`)
export interface Point<T = ReportDay> { day: string; row: T | null }

/** All days of the chart. It begins when the counting began, but is at least a week wide. A day without a row had no upload, or the server was off. */
export function calendar<T extends { day: string } = ReportDay>(report: { days: number; since: string | null; history: T[] }): Point<T>[] {
  const { history, days, since } = report
  const last = utc(history.at(-1)!.day)
  const first = Math.max(last - (days - 1) * DAY, Math.min(utc(since ?? history[0]!.day), last - 6 * DAY))
  const rows = new Map(history.map((x) => [x.day, x]))
  const result: Point<T>[] = []
  for (let t = first; t <= last; t += DAY) {
    const day = new Date(t).toISOString().slice(0, 10)
    result.push({ day, row: rows.get(day) ?? null })
  }
  return result
}

/** The day with the most people at the same time. The first one of several, as in the chart */
export const busiest = ({ history }: PeopleReport) => history.reduce<PeopleDay | null>((a, b) => (b.people > (a?.people ?? 0) ? b : a), null)

/** For the table: a day can be known only in one of the two lists. The newest is first. */
export function eachDay(report: Report): { day: string; row: ReportDay | null; people: number | null }[] {
  const people = new Map(report.together.history.map((x) => [x.day, x.people]))
  const rows = new Map(report.history.map((x) => [x.day, x]))
  const { since } = report.together
  return [...new Set([...rows.keys(), ...people.keys()])].sort().reverse()
    .map((day) => ({ day, row: rows.get(day) ?? null, people: people.get(day) ?? (since && day >= since ? 0 : null) }))
}

export const formatDay = (day: string, year = true) => new Date(utc(day)).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}), timeZone: 'UTC' })

/** Round numbers from 0 to at least `max`. */
export function ticks(max: number, whole = false, n = 4): number[] {
  if (!(max > 0)) return [0, 1]
  const raw = max / n
  const power = 10 ** Math.floor(Math.log10(raw))
  let step = [1, 2, 5, 10].map((x) => x * power).find((x) => x >= raw)!
  if (whole) step = Math.max(1, Math.round(step))
  const result = [0]
  while (result.at(-1)! < max) result.push(result.length * step)
  return result
}

export type SortBy = 'name' | 'owner' | 'recordings' | 'databases' | 'size_bytes' | 'uploads' | 'last_used_at'
const names = new Intl.Collator('en', { numeric: true, sensitivity: 'base' })

/** Deleted ones are always at the end. */
export function sortSpaces(rows: WorkspaceRow[], by: SortBy, down: boolean): WorkspaceRow[] {
  return [...rows].sort((a, b) => {
    if (!a.trashed_at !== !b.trashed_at) return a.trashed_at ? 1 : -1
    const [x, y] = [a[by], b[by]]
    const order = typeof x === 'string' ? names.compare(x, y as string) : (x as number) - (y as number)
    return (down ? -order : order) || names.compare(a.name, b.name)
  })
}

export type PeopleState = 'all' | 'full' | 'away' | 'disabled'
export type PeopleKind = 'all' | 'team' | 'none' | 'admin'
export type PeopleBy = 'name' | 'team' | 'used_bytes' | 'last_login_at'
export interface PeopleFilter { search: string; kind: PeopleKind; state: PeopleState }

const isAway = (p: PersonRow, now: number) => now - Date.parse(p.last_login_at) >= AWAY_DAYS * DAY
/** All words have to be in the name, the user name or the team. */
export function findPeople(people: PersonRow[], { search, kind, state }: PeopleFilter, now = Date.now()): PersonRow[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return people.filter((p) => {
    const text = `${p.name} ${p.username} ${p.team ?? ''}`.toLowerCase()
    return (kind === 'all' || (kind === 'admin' ? p.role === 'admin' : (kind === 'team') === (p.team_id !== null))) && words.every((x) => text.includes(x))
      && (state === 'all' || (state === 'full' ? p.used_bytes >= NEARLY_FULL * p.quota_bytes : state === 'away' ? isAway(p, now) : !p.active))
  })
}

export function sortPeople(people: PersonRow[], by: PeopleBy, down: boolean): PersonRow[] {
  return [...people].sort((a, b) => {
    const order = by === 'name' ? names.compare(a.name, b.name) : by === 'team' ? names.compare(a.team ?? '', b.team ?? '') : by === 'last_login_at' ? Date.parse(a.last_login_at) - Date.parse(b.last_login_at) : a[by] - b[by]
    return (down ? -order : order) || names.compare(a.name, b.name) || names.compare(a.username, b.username)
  })
}

/** Everybody has My workspace, also those who never use it. */
export const isEmptyOwn = (w: WorkspaceRow) => !w.team_id && !w.recordings

/** All words have to be in the name, the cost center, what the team does, or the name of a manager. */
export function findTeamRows(teams: TeamRow[], search: string): TeamRow[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  return teams.filter((x) => { const text = `${x.name} ${x.cost_center} ${x.about} ${x.managers.join(' ')}`.toLowerCase(); return words.every((w) => text.includes(w)) })
}

export const tokensOf = (x: AiNumbers) => x.prompt_tokens + x.answer_tokens
export const USES: Record<AiUse['kind'], string> = { search: 'Search in other recordings', vehicle: 'Signals of the vehicle view', find: 'Search in the signal list', assistant: 'AI Assistant' }

const FROM: Record<By, string> = { memory: 'Learned signals', name: 'Names and units', ai: 'AI' }
/** How good the suggestions of the vehicle view were: what people have kept of them. */
export const suggestionRows = (ai: AiReport) => (Object.keys(FROM) as By[]).flatMap((by) => {
  const { kept, changed } = ai.suggestions[by]
  return kept + changed ? [{ from: FROM[by], kept, changed, share: `${Math.round((100 * kept) / (kept + changed))} %` }] : []
})

export const totalOf = (rows: AiNumbers[]): AiNumbers => rows.reduce((a, b) => ({
  questions: a.questions + b.questions, failed: a.failed + b.failed, uncounted: a.uncounted + b.uncounted,
  prompt_tokens: a.prompt_tokens + b.prompt_tokens, answer_tokens: a.answer_tokens + b.answer_tokens, seconds: a.seconds + b.seconds,
}), { questions: 0, failed: 0, uncounted: 0, prompt_tokens: 0, answer_tokens: 0, seconds: 0 })

/** Who has used the AI most. Without tokens, because the endpoint does not say them, the questions count. */
export const mostAi = (ai: AiReport, people: PersonRow[], n = 8) => people.flatMap((person) => (ai.people[person.id] ? [{ person, ...ai.people[person.id]! }] : []))
  .sort((a, b) => tokensOf(b) - tokensOf(a) || b.questions - a.questions).slice(0, n)

/** Bytes per second. Null: there was nothing to measure */
export const speedOf = (bytes: number, seconds: number) => (bytes > 0 && seconds > 0 ? bytes / seconds : null)
export const formatSpeed = (speed: number) => `${formatBytes(Math.round(speed))}/s`

/** "40 ms", "0.4 s", "42 s", "4 min 33 s", "1 h 5 min" */
export function formatTook(seconds: number): string {
  if (seconds < 0.095) return `${Math.round(seconds * 1000)} ms`
  if (seconds < 9.95) return `${seconds.toFixed(1)} s`
  const s = Math.round(seconds)
  if (s < 60) return `${s} s`
  const two = (n: number, big: string, rest: number, small: string) => `${n} ${big}${rest ? ` ${rest} ${small}` : ''}`
  if (s < 3600) return two(Math.floor(s / 60), 'min', s % 60, 's')
  const minutes = Math.round(s / 60)
  return two(Math.floor(minutes / 60), 'h', minutes % 60, 'min')
}

const TIMES = ['files', 'size_bytes', 'uploads', 'upload_seconds', 'wait_seconds', 'read_seconds'] as const
export const timesTotal = (times: FileTimesReport) => Object.fromEntries(TIMES.map((key) => [key, times.formats.reduce((n, x) => n + x[key], 0)])) as Pick<FileTimes, (typeof TIMES)[number]>

type Cell = string | number | null
/** People choose these names, and a spreadsheet would run a text that begins like a formula. */
const safe = (rows: Cell[][]): Cell[][] => rows.map((row) => row.map((cell) => (typeof cell === 'string' && /^[=+\-@\t\r]/.test(cell) ? `'${cell}` : cell)))

const AI_HEAD = ['questions', 'without a useful answer', 'tokens not known', 'tokens of the questions', 'tokens of the answers']
const aiCells = (x: AiNumbers): Cell[] => [x.questions, x.failed, x.uncounted, x.prompt_tokens, x.answer_tokens]

/** Days without a question are left out. */
export const aiTable = (ai: AiReport): Cell[][] => [
  ['Day', ...AI_HEAD.map((x) => x[0]!.toUpperCase() + x.slice(1))],
  ...ai.history.filter((x) => x.questions).map((x) => [x.day, ...aiCells(x)]),
]

export const spacesTable = (report: Report): Cell[][] => safe([
  ['Workspace', 'Team or person', 'User name', 'Open to', 'Recordings', 'Databases', 'Size (bytes)', `Uploads in ${report.days} days`, 'Created', 'Last used', 'Deleted'],
  ...sortSpaces(report.workspaces, 'size_bytes', true).map((w) => [w.name, w.owner, w.owner_username, openTo(w), w.recordings, w.databases, w.size_bytes, w.uploads, w.created_at, w.last_used_at, w.trashed_at]),
])

export const peopleTable = (report: Report, people = report.people): Cell[][] => safe([
  ['Name', 'User name', 'Role', 'Team', 'Manager', 'Used in My workspace (bytes)', 'Limit (bytes)', 'Last sign-in', ...(report.ai ? AI_HEAD.map((x) => `AI in ${report.days} days: ${x}`) : [])],
  ...people.map((p) => [p.name, p.username, ROLES[p.role], p.team, p.manager ? 'Yes' : '', p.used_bytes, p.quota_bytes, p.last_login_at, ...(report.ai ? aiCells(report.ai.people[p.id] ?? totalOf([])) : [])]),
])

export const teamsTable = (teams: TeamRow[]): Cell[][] => safe([
  ['Team', 'Cost center', 'What it does', 'Managers', 'People', 'Workspaces', 'Used (bytes)', 'Limit (bytes)', 'Created'],
  ...teams.map((x) => [x.name, x.cost_center, x.about, x.managers.join(', '), x.people, x.workspaces, x.used_bytes, x.quota_bytes, x.created_at]),
])

/** The files that are on the page, each once */
export const timesTable = ({ latest, slowest }: FileTimesReport): Cell[][] => safe([
  ['Ready', 'Recording', 'Workspace', 'Format', 'Size (bytes)', 'Upload (s)', 'Waiting (s)', 'Reading (s)', 'Preparing signals (s)'],
  ...[...new Map([...latest, ...slowest].map((x) => [x.id, x])).values()].map((x) => [x.at, x.filename, x.workspace, x.format, x.size_bytes, x.upload_seconds, x.wait_seconds, x.read_seconds, x.prepare_seconds]),
])
