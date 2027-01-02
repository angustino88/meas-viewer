import { describe, expect, it } from 'vitest'
import type { TeamRequest } from '../../api/types'
import { findTeams, gains, list, newAnswer, period, rights, whyText } from './teams'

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
