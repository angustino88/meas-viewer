import { describe, expect, it } from 'vitest'
import type { AiNumbers, FileTimesFormat, FileTimesRow, PersonRow, Report, WorkspaceRow } from '../../api/types'
import { aiTable, busiest, calendar, eachDay, findPeople, formatSpeed, formatTook, hints, largest, mostAi, mostUploads, type PeopleFilter, peopleTable, sortPeople, sortSpaces, spacesTable, speedOf, suggestionRows, ticks, timesTable, timesTotal, totalOf } from './report'

const NOW = Date.parse('2026-12-23T12:00:00Z')
const ago = (days: number) => new Date(NOW - days * 86_400_000).toISOString()
const space = (x: Partial<WorkspaceRow>): WorkspaceRow => ({
  id: x.name ?? 'w', name: 'W', role: 'owner', mine: false, owner: 'Ann', owner_id: 'ann', owner_username: 'ann@example.com', first: false, examples: false,
  recordings: 1, databases: 2, as_admin: false, size_bytes: 10, members: 0, uploads: 0, created_at: ago(200), last_used_at: ago(1), trashed_at: null, gone_at: null, is_new: false, link_key: null, link_edit: false, ...x,
})
const person = (x: Partial<PersonRow>): PersonRow => ({ id: 'ann', name: 'Ann', username: 'ann@example.com', role: 'member', fixed: false, active: true, workspaces: 1, used_bytes: 0, quota_bytes: 1000, last_login_at: ago(1), ...x })
const report = (x: Partial<Report>): Report => ({
  days: 30, ai: null, times: { since: null, history: [], formats: [], latest: [], slowest: [] }, since: '2026-12-01', history: [], together: { since: null, history: [] }, disk_total: 100, disk_free: 50, disk_warn_percent: 80, disk_block_percent: 90,
  trash_bytes: 0, nobody_recordings: 0, nobody_bytes: 0, workspaces: [], people: [person({})], ...x,
})
const texts = (x: Partial<Report>) => hints(report(x), NOW).map((h) => h.text)

describe('what to look at', () => {
  it('says nothing when all is well', () => {
    expect(texts({ workspaces: [space({}), space({ first: true, recordings: 0, last_used_at: ago(300) })] })).toEqual([])
  })
  it('warns about the disk and the limits of people', () => {
    expect(texts({ disk_free: 15 })).toEqual(['The disk is 85% full.'])
    expect(hints(report({ disk_free: 5 }), NOW)[0]).toMatchObject({ tone: 'error', text: 'The disk is 95% full, so new uploads are blocked.' })
    expect(texts({ people: [person({ used_bytes: 799 }), person({ name: 'Bob', used_bytes: 800 }), person({ name: 'Cat', used_bytes: 1000 })] }))
      .toEqual(['Bob uses 800 B of 1.0 kB.', 'Cat uses 1.0 kB of 1.0 kB and cannot upload any more.'])
  })
  it('finds owners who are away, and workspaces that nobody uses', () => {
    const people = [person({ last_login_at: ago(120) }), person({ id: 'bob', name: 'Bob' })]
    const bob = { owner: 'Bob', owner_id: 'bob' }
    const found = texts({ people, workspaces: [space({ name: 'A' }), space({ name: 'B', first: true, recordings: 0 }), space({ name: 'C', ...bob, last_used_at: ago(70) }), space({ name: 'D', ...bob, last_used_at: ago(70), trashed_at: ago(1) })] })
    expect(found).toHaveLength(2)
    expect(found[0]).toContain('Ann, who owns “A”, has not signed in for 120 days')
    expect(found[1]).toBe('“C” of Bob was not used for 70 days.')
  })
  it('tells about recordings of nobody', () => {
    expect(texts({ nobody_recordings: 1, nobody_bytes: 5 })[0]).toContain('1 recording (5 B) from the time without login belongs to nobody')
  })
})

describe('people at the same time', () => {
  const day = (n: number, people: number) => ({ day: `2026-12-0${n}`, people, at: people ? `2026-12-0${n}T10:20:00Z` : null })
  it('has the day with the most of them', () => {
    expect(busiest({ since: '2026-12-01', history: [day(1, 2), day(2, 5), day(4, 5), day(5, 0)] })?.day).toBe('2026-12-02')
    expect(busiest({ since: null, history: [day(5, 0)] })).toBeNull()
  })
  it('is in the table of the days, also when the counting began later', () => {
    const row = (n: number) => ({ day: `2026-12-0${n}`, uploads: n, recordings: 1, size_bytes: 1 })
    const days = eachDay(report({ history: [row(1), row(2), row(3)], together: { since: '2026-12-02', history: [day(2, 4), day(5, 1)] } }))
    expect(days.map((x) => [x.day.slice(-1), x.row?.uploads, x.people])).toEqual([['5', undefined, 1], ['3', 3, 0], ['2', 2, 4], ['1', 1, null]])
  })
})

it('puts the smaller workspaces together', () => {
  const rows = Array.from({ length: 12 }, (_, i) => space({ name: `w${i}`, size_bytes: i }))
  const { rows: top, others, othersBytes } = largest(rows, 8)
  expect(top.map((w) => w.size_bytes)).toEqual([11, 10, 9, 8, 7, 6, 5, 4])
  expect([others, othersBytes]).toEqual([3, 6]) // not the empty one
  expect(largest(rows.slice(0, 10), 8)).toMatchObject({ others: 0, othersBytes: 0 }) // no "1 other"
})

it('lists where most is uploaded', () => {
  const rows = [space({ name: 'none' }), space({ name: 'some', uploads: 2 }), space({ name: 'most', uploads: 9 })]
  expect(mostUploads(rows).map((w) => w.name)).toEqual(['most', 'some'])
  expect(mostUploads(rows, 1)).toHaveLength(1)
})

describe('the days', () => {
  const day = (day: string) => ({ day, uploads: 1, recordings: 1, size_bytes: 1 })
  const range = (x: ReturnType<typeof calendar>) => [x.length, x[0]!.day, x.at(-1)!.day]
  it('begin when the counting began, but are a week at least', () => {
    expect(range(calendar({ days: 30, since: '2026-12-23', history: [day('2026-12-23')] }))).toEqual([7, '2026-12-17', '2026-12-23'])
    expect(range(calendar({ days: 30, since: '2026-12-10', history: [day('2026-12-10'), day('2026-12-23')] }))).toEqual([14, '2026-12-10', '2026-12-23'])
    expect(range(calendar({ days: 30, since: '2026-01-01', history: [day('2026-12-23')] }))).toEqual([30, '2026-11-24', '2026-12-23'])
    expect(range(calendar({ days: 7, since: null, history: [day('2026-12-23')] }))).toEqual([7, '2026-12-17', '2026-12-23'])
  })
  it('keep those without a number', () => {
    const points = calendar({ days: 7, since: '2026-12-01', history: [day('2026-12-20'), day('2026-12-23')] })
    expect(points.filter((p) => p.row).map((p) => p.day)).toEqual(['2026-12-20', '2026-12-23'])
  })
})

it('has round numbers on the axis', () => {
  expect(ticks(0)).toEqual([0, 1])
  expect(ticks(7.3e9)).toEqual([0, 2e9, 4e9, 6e9, 8e9])
  expect(ticks(3, true)).toEqual([0, 1, 2, 3])
  expect(ticks(1, true)).toEqual([0, 1])
  expect(ticks(100)).toEqual([0, 50, 100])
})

it('sorts, with deleted ones at the end', () => {
  const rows = [space({ name: 'b10' }), space({ name: 'b9' }), space({ name: 'a', trashed_at: ago(1), size_bytes: 99 }), space({ name: 'c', size_bytes: 50 })]
  expect(sortSpaces(rows, 'name', false).map((w) => w.name)).toEqual(['b9', 'b10', 'c', 'a'])
  expect(sortSpaces(rows, 'size_bytes', true).map((w) => w.name)).toEqual(['c', 'b9', 'b10', 'a'])
})

it('writes no formulas into a CSV file', () => {
  const r = report({ workspaces: [space({ name: '=HYPERLINK("x")', size_bytes: 5 })], people: [person({ name: '@Ann', role: 'admin' })] })
  expect(spacesTable(r)[1]!.slice(0, 7)).toEqual(['\'=HYPERLINK("x")', 'Ann', 'ann@example.com', 1, 1, 2, 5])
  expect(peopleTable(r)[1]!.slice(0, 3)).toEqual(["'@Ann", 'ann@example.com', 'Administrator'])
})

describe('the use of the AI', () => {
  const used = (questions: number, tokens: number): AiNumbers => ({ questions, failed: 1, uncounted: 0, prompt_tokens: tokens, answer_tokens: 5, seconds: 2 })
  const people = ['ann', 'bob', 'cat'].map((id) => person({ id, name: id }))
  const suggestions = { name: { kept: 0, changed: 0 }, memory: { kept: 9, changed: 0 }, ai: { kept: 2, changed: 1 } }
  const ai = { suggestions, since: '2026-12-20', history: [{ day: '2026-12-20', ...used(2, 100) }, { day: '2026-12-23', ...used(0, 0) }], uses: [], people: { ann: used(1, 10), cat: used(1, 90), gone: used(9, 999) } }
  it('is added up, and shows who used most', () => {
    expect(totalOf(ai.history)).toMatchObject({ questions: 2, prompt_tokens: 100, answer_tokens: 10, failed: 2 })
    expect(mostAi(ai, people).map((x) => x.person.name)).toEqual(['cat', 'ann'])
    const untold = { ...ai, people: { ann: { ...used(1, 0), answer_tokens: 0 }, bob: { ...used(4, 0), answer_tokens: 0 } } }
    expect(mostAi(untold, people).map((x) => x.person.name)).toEqual(['bob', 'ann'])
  })
  it('says how many suggestions were kept', () => {
    expect(suggestionRows(ai)).toEqual([{ from: 'Learned signals', kept: 9, changed: 0, share: '100 %' }, { from: 'AI', kept: 2, changed: 1, share: '67 %' }])
  })
  it('is in the tables', () => {
    expect(aiTable(ai)).toEqual([['Day', 'Questions', 'Without a useful answer', 'Tokens not known', 'Tokens of the questions', 'Tokens of the answers'], ['2026-12-20', 2, 1, 0, 100, 5]])
    const table = peopleTable(report({ ai, people }))
    expect(table.map((row) => row.length)).toEqual([12, 12, 12, 12])
    expect(table[2]!.slice(7)).toEqual([0, 0, 0, 0, 0])
    expect(peopleTable(report({ people }))[0]).toHaveLength(7) // no AI on this server
  })
})

describe('the list of people', () => {
  const people = [
    person({ id: '1', name: 'Zoe Ant', username: 'zoe@example.com', role: 'visitor', used_bytes: 900 }),
    person({ id: '2', name: 'Bob', username: 'bob@example.com', role: 'admin', last_login_at: ago(95) }),
    person({ id: '3', name: 'Ann', username: 'zz@example.com', active: false, used_bytes: 5 }),
  ]
  const find = (x: Partial<PeopleFilter>) => findPeople(people, { search: '', role: 'all', state: 'all', ...x }, NOW).map((p) => p.id)
  it('is filtered by words, role and what needs a look', () => {
    expect(find({})).toEqual(['1', '2', '3'])
    expect(find({ search: ' ant ZOE ' })).toEqual(['1'])
    expect(find({ search: 'zz' })).toEqual(['3'])
    expect(find({ role: 'admin' })).toEqual(['2'])
    expect([find({ state: 'full' }), find({ state: 'away' }), find({ state: 'disabled' })]).toEqual([['1'], ['2'], ['3']])
    expect(find({ role: 'admin', state: 'full' })).toEqual([])
  })
  it('is sorted', () => {
    const sort = (...x: [Parameters<typeof sortPeople>[1], boolean]) => sortPeople(people, ...x).map((p) => p.id).join('')
    expect([sort('name', false), sort('name', true), sort('role', true), sort('used_bytes', true), sort('last_login_at', false)]).toEqual(['321', '123', '231', '132', '231'])
  })
  it('is saved as it is filtered', () => {
    expect(peopleTable(report({ people }), [people[1]!])).toHaveLength(2)
  })
})

describe('the times of files', () => {
  it('are easy to read', () => {
    expect([0.04, 0.0951, 9.96, 59.6, 60, 273, 3599.7, 3900].map(formatTook)).toEqual(['40 ms', '0.1 s', '10 s', '1 min', '1 min', '4 min 33 s', '1 h', '1 h 5 min'])
    expect(formatSpeed(speedOf(5e9, 98)!)).toBe('51 MB/s')
    expect([speedOf(0, 4), speedOf(4, 0)]).toEqual([null, null])
  })
  it('are summed up, and saved with each file once', () => {
    const format = (x: Partial<FileTimesFormat>) => ({ format: 'blf', files: 1, size_bytes: 10, uploads: 0, upload_seconds: 0, wait_seconds: 2, read_seconds: 3, ...x }) as FileTimesFormat
    const file = (id: string): FileTimesRow => ({ id, at: ago(1), filename: '=a.blf', workspace: null, format: 'blf', size_bytes: 1, upload_seconds: null, wait_seconds: 0, read_seconds: 1, prepare_seconds: null })
    const times = { since: null, history: [], formats: [format({}), format({ files: 2, uploads: 1 })], latest: [file('a'), file('b')], slowest: [file('b')] }
    expect(timesTotal(times)).toEqual({ files: 3, size_bytes: 20, uploads: 1, upload_seconds: 0, wait_seconds: 4, read_seconds: 6 })
    const table = timesTable(times)
    expect(table).toHaveLength(3)
    expect(table[1]![1]).toBe("'=a.blf")
  })
})
