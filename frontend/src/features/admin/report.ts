import type { Report, ReportDay, WorkspaceRow } from '../../api/types'
import { formatBytes } from '../../shared/format'

const DAY = 86_400_000
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

export const inUse = (report: Report) => report.workspaces.filter((w) => !w.trashed_at)
export const diskPercent = (r: Report) => 100 * (1 - r.disk_free / r.disk_total)

export interface Hint { tone: 'error' | 'warning'; text: string; workspace?: WorkspaceRow }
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
  for (const p of report.people) {
    const part = p.used_bytes / report.quota_bytes
    if (part >= NEARLY_FULL) result.push({ tone: part >= 1 ? 'error' : 'warning', text: `${p.name} uses ${formatBytes(p.used_bytes)} of ${formatBytes(report.quota_bytes)}${part >= 1 ? ' and cannot upload any more' : ''}.` })
  }
  const lastLogin = new Map(report.people.map((p) => [p.id, Date.parse(p.last_login_at)]))
  const ago = (time: number) => Math.floor((now - time) / DAY)
  for (const w of inUse(report)) {
    const away = ago(lastLogin.get(w.owner_id) ?? now)
    // An empty first workspace is there for everybody, and cannot be deleted.
    if (away >= AWAY_DAYS && (w.recordings > 0 || w.members > 0)) result.push({ tone: 'warning', workspace: w, text: `${w.owner}, who owns “${w.name}”, has not signed in for ${away} days. You can make somebody else the owner.` })
    else if (!w.first && ago(Date.parse(w.last_used_at)) >= UNUSED_DAYS) result.push({ tone: 'warning', workspace: w, text: `“${w.name}” of ${w.owner} was not used for ${ago(Date.parse(w.last_used_at))} days.` })
  }
  if (report.nobody_recordings) result.push({ tone: 'warning', text: `${count(report.nobody_recordings, 'recording')} (${formatBytes(report.nobody_bytes)}) from the time without login ${report.nobody_recordings === 1 ? 'belongs' : 'belong'} to nobody. Nobody can open them. They expire like others, except when they are pinned.` })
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

export const checked = (w: WorkspaceRow) => w.passed + w.failed
export const mostFailed = (rows: WorkspaceRow[], n = 8) => rows.filter((w) => checked(w) > 0).sort((a, b) => b.failed - a.failed || checked(b) - checked(a)).slice(0, n)

const utc = (day: string) => Date.parse(`${day}T00:00:00Z`)
export interface Point { day: string; row: ReportDay | null }

/** All days of the chart. It begins when the counting began, but is at least a week wide. A day without a row had no upload, or the server was off. */
export function calendar(report: Pick<Report, 'days' | 'since' | 'history'>): Point[] {
  const { history, days, since } = report
  const last = utc(history.at(-1)!.day)
  const first = Math.max(last - (days - 1) * DAY, Math.min(utc(since ?? history[0]!.day), last - 6 * DAY))
  const rows = new Map(history.map((x) => [x.day, x]))
  const result: Point[] = []
  for (let t = first; t <= last; t += DAY) {
    const day = new Date(t).toISOString().slice(0, 10)
    result.push({ day, row: rows.get(day) ?? null })
  }
  return result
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

export type SortBy = 'name' | 'owner' | 'members' | 'recordings' | 'size_bytes' | 'uploads' | 'failed' | 'last_used_at'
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

/** Everybody has a first workspace, also those who never use it. */
export const isEmptyFirst = (w: WorkspaceRow) => w.first && !w.recordings && !w.members

type Cell = string | number | null
/** People choose these names, and a spreadsheet would run a text that begins like a formula. */
const safe = (rows: Cell[][]): Cell[][] => rows.map((row) => row.map((cell) => (typeof cell === 'string' && /^[=+\-@\t\r]/.test(cell) ? `'${cell}` : cell)))

export const spacesTable = (report: Report): Cell[][] => safe([
  ['Workspace', 'Owner', 'User name of the owner', 'People', 'Recordings', 'Size (bytes)', `Uploads in ${report.days} days`, 'Passed', 'Failed', 'Created', 'Last used', 'Deleted'],
  ...sortSpaces(report.workspaces, 'size_bytes', true).map((w) => [w.name, w.owner, w.owner_username, w.members + 1, w.recordings, w.size_bytes, w.uploads, w.passed, w.failed, w.created_at, w.last_used_at, w.trashed_at]),
])

export const peopleTable = (report: Report): Cell[][] => safe([
  ['Name', 'User name', 'Role', 'Own workspaces', 'Used (bytes)', 'Limit (bytes)', 'Last sign-in'],
  ...report.people.map((p) => [p.name, p.username, p.role === 'admin' ? 'Administrator' : 'User', p.workspaces, p.used_bytes, report.quota_bytes, p.last_login_at]),
])
