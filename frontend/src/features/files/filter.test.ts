import { expect, it } from 'vitest'
import type { CheckResult, Measurement } from '../../api/types'
import { type FileFilter, filterFiles, isFiltered, NO_FILTER, noFile } from './filter'

const checks = (total: number, more: Partial<CheckResult> = {}) => ({ state: 'DONE', stale: false, checked_at: null, items: [{ kind: 'search', id: 's', name: 'Braking', total }], ...more }) as CheckResult
const day = (n: number) => new Date(2026, 11, n, 12).toISOString()
const file = (filename: string, created: number, more: Partial<Measurement> = {}) => ({ filename, format: filename.split('.')[1], created_at: day(created), start_time_ns: null, checks: null, ...more }) as Measurement
const ns = (text: string) => String(BigInt(Date.parse(text)) * 1_000_000n)
const files = [
  file('today.blf', 27, { checks: checks(2), start_time_ns: ns('2026-03-12T23:30:00Z') }),
  file('week.mf4', 21, { checks: checks(0) }),
  file('older.blf', 20, { checks: checks(0, { state: 'PENDING' }), start_time_ns: ns('2026-03-13T00:10:00Z') }),
  file('old.asc', 1, { checks: checks(0, { items: [{ kind: 'bus', name: 'Bus', counts: {}, limit: 1, problem: 'No log' }] }) }),
]
const list = (f: Partial<FileFilter>) => filterFiles(files, { ...NO_FILTER, ...f }, new Date(2026, 11, 27, 9)).map((m) => m.filename.split('.')[0]).join()

it('shows everything without a filter, also when no date is chosen yet', () => {
  expect(filterFiles(files, NO_FILTER)).toBe(files)
  expect(isFiltered({ ...NO_FILTER, date: 'recorded' })).toBe(false)
  expect(list({ period: 'range' })).toBe('today,week,older,old')
})

it('filters by type and by what the checks have found', () => {
  expect(list({ format: 'blf' })).toBe('today,older')
  expect(list({ checks: 'some' })).toBe('today')
  expect(list({ checks: 'none' })).toBe('week') // not those that are still checked, or could not be
  expect(list({ format: 'mf4', checks: 'some' })).toBe('')
})

it('counts whole days, with today', () => {
  expect(list({ period: '1' })).toBe('today')
  expect(list({ period: '7' })).toBe('today,week')
  expect(list({ period: '30' })).toBe('today,week,older,old')
})

it('takes the first and the last day along, in any order, and one of them is enough', () => {
  expect(list({ period: 'range', from: '2026-12-20', to: '2026-12-21' })).toBe('week,older')
  expect(list({ period: 'range', from: '2026-12-21', to: '2026-12-20' })).toBe('week,older')
  expect(list({ period: 'range', from: '2026-12-21' })).toBe('today,week')
  expect(list({ period: 'range', to: '2026-12-20' })).toBe('older,old')
})

it('takes the day of a bus log as it is in the file', () => {
  expect(list({ date: 'recorded', period: 'range', from: '2026-03-12', to: '2026-03-12' })).toBe('today')
  expect(list({ date: 'recorded', period: 'range', from: '2026-03-13' })).toBe('older') // not those without a date
})

it('says why nothing is there', () => {
  expect(noFile('ice', false)).toBe('No file matches “ice”.')
  expect(noFile('', true)).toBe('No file fits the filters.')
  expect(noFile('ice', true)).toBe('No file matches “ice” and fits the filters.')
})
