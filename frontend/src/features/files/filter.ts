import type { Measurement } from '../../api/types'
import { foundSomething } from '../checks/checks'
import { isCanLog } from '../workspace/compare'

/** What of the files is listed. Empty: everything. `from` and `to` are days as "2026-12-27", and only count with the period `range`. */
export interface FileFilter {
  format: string
  checks: '' | 'some' | 'none'
  date: 'created' | 'recorded' // which one `period` is about
  period: '' | '1' | '7' | '30' | '365' | 'range'
  from: string
  to: string
}
export const NO_FILTER: FileFilter = { format: '', checks: '', date: 'created', period: '', from: '', to: '' }
/** The number is that of the days, with today. */
export const PERIODS: Record<Exclude<FileFilter['period'], ''>, string> = { 1: 'Today', 7: 'Last 7 days', 30: 'Last 30 days', 365: 'Last 365 days', range: 'Choose dates' }

const byDate = ({ period, from, to }: FileFilter) => period !== '' && (period !== 'range' || !!from || !!to)
export const isFiltered = (f: FileFilter) => !!f.format || !!f.checks || byDate(f)

const dayOf = (date: Date, timeZone?: string) => date.toLocaleDateString('sv-SE', { timeZone }) // as "2026-12-27", so that days can be compared as texts
/** The day that the list shows. Bus logs have the time as it is in the file, see formatStart. */
function dayIn(m: Measurement, date: FileFilter['date']): string | null {
  if (date === 'created') return dayOf(new Date(m.created_at))
  return m.start_time_ns === null ? null : dayOf(new Date(Number(m.start_time_ns) / 1e6), isCanLog(m) ? 'UTC' : undefined)
}

function daysOf({ period, from, to }: FileFilter, now: Date): [string, string] {
  if (period !== 'range') return [dayOf(new Date(now.getFullYear(), now.getMonth(), now.getDate() - Number(period) + 1)), '9999']
  return from && to && from > to ? [to, from] : [from, to || '9999']
}

/** Files without a date fit to no period, and those that were not checked to no result. */
export function filterFiles(files: Measurement[], f: FileFilter, now = new Date()): Measurement[] {
  if (!isFiltered(f)) return files
  const [first, last] = byDate(f) ? daysOf(f, now) : ['', '']
  return files.filter((m) => {
    if (f.format && m.format !== f.format) return false
    if (f.checks) {
      if (m.checks?.state !== 'DONE') return false
      const some = foundSomething(m.checks)
      if (f.checks === 'some' ? !some : some || !m.checks.items.some((x) => !x.problem)) return false
    }
    if (!byDate(f)) return true
    const day = dayIn(m, f.date)
    return day !== null && day >= first && day <= last
  })
}

/** Why a list is empty. */
export const noFile = (search: string, filtered: boolean) => `No file ${[search && `matches “${search}”`, filtered && 'fits the filters'].filter(Boolean).join(' and ')}.`
