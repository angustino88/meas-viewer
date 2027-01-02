import { describe, expect, it } from 'vitest'
import type { Bill, TeamAnswered, TeamRequest, TeamService } from '../../api/types'
import { billState, billTable, changeText, daysOfMonth, decisions, findTeams, gains, list, newAnswer, period, rights, whyText } from './teams'

const request = (x: Partial<TeamRequest>): TeamRequest => ({ team: 'Brakes', new: false, cost_center: '', reason: 'Tests', state: 'waiting', answer: '', unseen: false, created_at: '2026-12-01T10:00:00Z', decided_at: null, decided_by: null, ...x })
const limits = { person_bytes: 5e9, team_bytes: 200e9, visitor_signals: 10 }

it('says what people get in a team with the numbers of this server', () => {
  expect(gains(limits)[1]).toBe('500 signals per graph instead of 10')
  expect(rights({ ...limits, visitor_signals: 3 }).slice(0, 2)).toEqual([['Storage in My workspace', '5 GB', '5 GB'], ['Signals per graph', '3', '500']])
  expect(whyText('signals', { visitor_signals: 1 })).toContain('up to 1 signal.')
})

describe('an answer', () => {
  const brakes = { id: 'a', name: 'Brakes', role: 'member', waiting: 0 } as const
  it('is new until it was read', () => {
    expect(newAnswer({ team: null, request: null })).toBeNull()
    expect(newAnswer({ team: null, request: request({}) })).toBeNull()
    expect(newAnswer({ team: brakes, request: request({ state: 'approved', unseen: true }) })).toBe('approved')
    expect(newAnswer({ team: brakes, request: request({ state: 'approved' }) })).toBeNull()
    expect(newAnswer({ team: null, request: request({ state: 'declined', unseen: true }) })).toBe('declined')
    expect(newAnswer({ team: { ...brakes, name: 'Axles' }, request: request({ state: 'declined', unseen: true }) })).toBe('declined')
  })
  it('is left out when the person is not in this team any more', () => {
    expect(newAnswer({ team: null, request: request({ state: 'approved', unseen: true }) })).toBeNull()
    expect(newAnswer({ team: { ...brakes, name: 'Axles' }, request: request({ state: 'approved', unseen: true }) })).toBeNull()
  })
})

it('says from when to when a proxy answers', () => {
  const of = (first_day: string, last_day: string | null) => period({ first_day, last_day }, '2027-01-25')
  expect(of('2027-01-26', '2027-02-05')).toBe('from 26 Jan 2027 to 5 Feb 2027')
  expect(of('2027-01-26', null)).toBe('from 26 Jan 2027')
  expect(of('2027-01-25', '2027-02-05')).toBe('until 5 Feb 2027')
  expect(of('2027-01-01', null)).toBe('now')
})

it('writes names as a sentence', () => {
  expect([[], ['Ann'], ['Ann', 'Bob'], ['Ann', 'Bob', 'Carla']].map(list)).toEqual(['', 'Ann', 'Ann and Bob', 'Ann, Bob and Carla'])
})

it('finds a team by its name, what it does, and its managers', () => {
  const teams = [{ name: 'Brakes', about: 'ABS and ESP', managers: ['Ann Example'] }, { name: 'Axles', about: '', managers: ['Bob Example'] }]
  const found = (text: string) => findTeams(teams, text).map((x) => x.name)
  expect(found('')).toEqual(['Brakes', 'Axles'])
  expect(found('abs ann')).toEqual(['Brakes'])
  expect(found('example')).toHaveLength(2)
  expect(found('abs bob')).toEqual([])
})

const bill = (x: Partial<Bill>): Bill => ({
  id: 'b', month: '2026-12-01', name: 'Brakes', cost_center: '4711', lines: [{ part: 'people', text: '2 people, €25.00 each', amount: 50e6 }, { part: 'correction', text: '=1+1', amount: -12.5e6 }], total: 37.5e6, state: 'open',
  object_until: '2027-01-08', can_object: true, can_charge: false, created_at: '2027-01-01T00:20:00Z', charged_at: null, charged_by: null, objections: [], ...x,
})

it('says where a bill stands', () => {
  const objection = { text: 'No', by: 'Ann', at: '2027-01-02T10:00:00Z', answer: '', answered_by: null, answered_at: null }
  expect(billState(bill({}), '2027-01-08')).toBe('Open for objections until 8 Jan 2027')
  expect(billState(bill({}), '2027-01-09')).toBe('Ready to be charged')
  expect(billState(bill({ objections: [objection] }), '2027-01-09')).toBe('Objection under review')
  expect(billState(bill({ objections: [{ ...objection, answered_at: '2027-01-03T10:00:00Z' }] }), '2027-01-09')).toBe('Ready to be charged')
  expect(billState(bill({ state: 'charged', charged_at: '2027-01-11T10:00:00Z' }))).toBe('Charged on 11 Jan 2027')
})

it('writes bills for the finance department, without formulas in the texts', () => {
  expect(billTable([bill({ charged_at: '2027-01-11T10:00:00Z', name: '-Brakes' })], 'EUR').slice(1)).toEqual([
    ['2026-12', "'-Brakes", '4711', 'Subscriptions', '2 people, €25.00 each', '50.00', 'EUR', '2027-01-11'],
    ['2026-12', "'-Brakes", '4711', 'Correction', "'=1+1", '-12.50', 'EUR', '2027-01-11'],
  ])
})

it('lists all answers, the last one first', () => {
  const person = { id: 'a', state: 'approved', answer: '', by: 'Bob', for_: 'Ann' } as const
  const answered: TeamAnswered[] = [{ ...person, name: 'Carla', amount: null, at: '2027-01-02T10:00:00Z' }, { ...person, name: 'David', amount: 50e6, for_: null, at: '2027-01-04T10:00:00Z' }]
  const service: TeamService = { id: 's', text: 'Import', amount: 90e6, feedback: null, state: 'declined', answer: 'No', created_at: '', decided_at: '2027-01-03T10:00:00Z', decided_by: 'Ann', decided_for: null }
  const services = [service, { ...service, text: 'Outage', amount: -5e6, state: 'approved' as const, decided_at: '2027-01-01T10:00:00Z' }, { ...service, state: 'waiting' as const }]
  expect(decisions({ answered, services, currency: 'EUR' }).map((x) => [x.title, x.about, x.by])).toEqual([
    ['David', 'Additional AI budget, €50.00', 'Bob'], ['Import', 'Service, €90.00', 'Ann'], ['Carla', 'Team membership', 'Bob, for Ann'], ['Outage', 'Credit, -€5.00', 'Ann'],
  ])
})

it('shows limits in the history as amounts', () => {
  expect(changeText({ what: 'most', before: '', after: '900000000' }, 'EUR')).toEqual(['Monthly limit', 'No limit', '€900.00'])
  expect(changeText({ what: 'ai_way', before: '', after: 'Personal tokens' }, 'EUR')).toEqual(['AI token', 'Not selected', 'Personal tokens'])
})

it('has all days of a month, also of a leap year', () => {
  const days = daysOfMonth('2028-02-01', [{ day: '2028-02-03' }])
  expect([days.length, days[2]!.row, days[3]!.row, days.at(-1)!.day]).toEqual([29, { day: '2028-02-03' }, null, '2028-02-29'])
  expect(daysOfMonth('2026-12-01', []).length).toBe(31)
})
