import { describe, expect, it } from 'vitest'
import type { AiNumbers, FileTimesFormat, FileTimesRow, PersonRow, Report, TeamRow, WorkspaceRow } from '../../api/types'
import { aiTable, busiest, calendar, eachDay, findPeople, findTeamRows, formatSpeed, formatTook, hints, largest, mostAi, mostUploads, type PeopleFilter, peopleTable, sortPeople, sortSpaces, spacesTable, speedOf, suggestionRows, teamsTable, ticks, timesTable, timesTotal, totalOf } from './report'

const NOW = Date.parse('2026-12-23T12:00:00Z')
const ago = (days: number) => new Date(NOW - days * 86_400_000).toISOString()
const space = (x: Partial<WorkspaceRow>): WorkspaceRow => ({
  id: x.name ?? 'w', name: 'W', role: 'owner', mine: false, owner: 'Brakes', owner_username: '', team_id: 'brakes', team_access: 'none', examples: false,
  recordings: 1, databases: 2, as_admin: false, size_bytes: 10, members: 0, uploads: 0, created_at: ago(200), last_used_at: ago(1), trashed_at: null, gone_at: null, is_new: false, link_key: null, link_edit: false, ...x,
})
const person = (x: Partial<PersonRow>): PersonRow => ({ id: 'ann', name: 'Ann', username: 'ann@example.com', role: 'member', fixed: false, active: true, team_id: null, team: null, manager: false, used_bytes: 0, quota_bytes: 1000, last_login_at: ago(1), ...x })
const report = (x: Partial<Report>): Report => ({
  days: 30, ai: null, times: { since: null, history: [], formats: [], latest: [], slowest: [] }, since: '2026-12-01', history: [], together: { since: null, history: [] }, disk_total: 100, disk_free: 50, disk_warn_percent: 80, disk_block_percent: 90,
  trash_bytes: 0, nobody_recordings: 0, nobody_bytes: 0, workspaces: [], teams: [], people: [person({})], ...x,
})
const own = { team_id: null, owner: 'Ann', owner_username: 'ann@example.com' }
const team = (x: Partial<TeamRow>): TeamRow => ({ id: 'brakes', name: 'Brakes', about: 'ABS', cost_center: '4711', managers: ['Ann'], people: 2, workspaces: 1, used_bytes: 0, quota_bytes: 1000, created_at: ago(100), ...x })
const texts = (x: Partial<Report>) => hints(report(x), NOW).map((h) => h.text)

describe('what needs attention', () => {
  it('says nothing when all is well', () => {
    expect(texts({ workspaces: [space({}), space({ ...own, recordings: 0, last_used_at: ago(300) })] })).toEqual([])
  })
  it('warns about the disk and the limits of teams and people', () => {
    expect(texts({ disk_free: 15 })).toEqual(['The disk is 85% full.'])
    expect(hints(report({ disk_free: 5 }), NOW)[0]).toMatchObject({ tone: 'error', text: 'The disk is 95% full, so new uploads are blocked.' })
    expect(texts({ people: [person({ used_bytes: 799 }), person({ name: 'Bob', used_bytes: 800 }), person({ name: 'Cat', used_bytes: 1000 })] }))
      .toEqual(['Bob uses 800 B of 1.0 kB.', 'Cat uses 1.0 kB of 1.0 kB and can no longer upload.'])
    expect(texts({ teams: [team({ used_bytes: 900 }), team({ quota_bytes: 0 })], people: [person({ team_id: 'brakes', manager: true })] })).toEqual(['Brakes uses 900 B of 1.0 kB.'])
  })
  it('finds people who are away, and workspaces that nobody uses', () => {
    const away = person({ last_login_at: ago(120) })
    const found = texts({ people: [away], workspaces: [space({ ...own, name: 'My workspace' }), space({ ...own, recordings: 0 }), space({ name: 'C', last_used_at: ago(70) }), space({ name: 'D', last_used_at: ago(70), trashed_at: ago(1) })] })
    expect(found).toEqual(['Ann has not signed in for 120 days. You can give the recordings in “My workspace” to a team.', '“C” of Brakes was not used for 70 days.'])
  })
  it('finds teams whose managers are all away', () => {
    const manager = (x: Partial<PersonRow>) => person({ team_id: 'brakes', manager: true, last_login_at: ago(100), ...x })
    expect(texts({ teams: [team({})], people: [manager({}), manager({ last_login_at: ago(95) }), manager({ manager: false, last_login_at: ago(1) })] })).toEqual(['No manager of Brakes has signed in for 95 days. Consider assigning another manager.'])
    expect(texts({ teams: [team({})], people: [manager({ active: false })] })[0]).toContain('No manager of Brakes can sign in')
    expect(texts({ teams: [team({})], people: [manager({}), manager({ last_login_at: ago(2) })] })).toEqual([])
  })
  it('tells about recordings of nobody', () => {
    expect(texts({ nobody_recordings: 1, nobody_bytes: 5 })[0]).toContain('1 recording (5 B) from before sign-in was enabled has no owner')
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
  expect(spacesTable(r)[1]!.slice(0, 7)).toEqual(['\'=HYPERLINK("x")', 'Brakes', '', 'Selected people', 1, 2, 5])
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
    expect(table.map((row) => row.length)).toEqual([13, 13, 13, 13])
    expect(table[2]!.slice(8)).toEqual([0, 0, 0, 0, 0])
    expect(peopleTable(report({ people }))[0]).toHaveLength(8) // no AI on this server
  })
})

describe('the list of people', () => {
  const people = [
    person({ id: '1', name: 'Zoe Ant', username: 'zoe@example.com', role: 'visitor', used_bytes: 900 }),
    person({ id: '2', name: 'Bob', username: 'bob@example.com', role: 'admin', team_id: 'a', team: 'Axles', last_login_at: ago(95) }),
    person({ id: '3', name: 'Ann', username: 'zz@example.com', team_id: 'b', team: 'Brakes', active: false, used_bytes: 5 }),
  ]
  const find = (x: Partial<PeopleFilter>) => findPeople(people, { search: '', kind: 'all', state: 'all', ...x }, NOW).map((p) => p.id)
  it('is filtered by words, team and what needs a look', () => {
    expect(find({})).toEqual(['1', '2', '3'])
    expect(find({ search: ' ant ZOE ' })).toEqual(['1'])
    expect(find({ search: 'zz' })).toEqual(['3'])
    expect(find({ search: 'brakes' })).toEqual(['3'])
    expect([find({ kind: 'admin' }), find({ kind: 'team' }), find({ kind: 'none' })]).toEqual([['2'], ['2', '3'], ['1']])
    expect([find({ state: 'full' }), find({ state: 'away' }), find({ state: 'disabled' })]).toEqual([['1'], ['2'], ['3']])
    expect(find({ kind: 'admin', state: 'full' })).toEqual([])
  })
  it('is sorted', () => {
    const sort = (...x: [Parameters<typeof sortPeople>[1], boolean]) => sortPeople(people, ...x).map((p) => p.id).join('')
    expect([sort('name', false), sort('name', true), sort('team', true), sort('used_bytes', true), sort('last_login_at', false)]).toEqual(['321', '123', '321', '132', '231'])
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

it('finds teams, and saves them', () => {
  const teams = [team({}), team({ id: 'axles', name: 'Axles', about: '', cost_center: '4812', managers: ['Bob'] })]
  expect([findTeamRows(teams, ''), findTeamRows(teams, '471 abs'), findTeamRows(teams, 'bob')].map((x) => x.map((y) => y.name))).toEqual([['Brakes', 'Axles'], ['Brakes'], ['Axles']])
  expect(teamsTable(teams)[1]).toEqual(['Brakes', '4711', 'ABS', 'Ann', 2, 1, 0, 1000, ago(100)])
})
