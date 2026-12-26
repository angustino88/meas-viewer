import { describe, expect, it } from 'vitest'
import type { MembershipRequest } from '../../api/types'
import { gains, newAnswer, rights, whyText } from './membership'

const request = (x: Partial<MembershipRequest>): MembershipRequest => ({ state: 'waiting', reason: 'Tests', answer: '', unseen: false, created_at: '2026-12-01T10:00:00Z', decided_at: null, ...x })

const limits = { visitor_bytes: 5e9, member_bytes: 50e9, admin_bytes: 100e9, visitor_signals: 10 }

it('says what members get with the numbers of this server', () => {
  expect(gains(limits).slice(0, 2)).toEqual(['50 GB instead of 5 GB', '500 signals at once instead of 10'])
  expect(rights({ ...limits, visitor_signals: 3 })[0]).toEqual(['Signals at once in the graph', '3', '500'])
  expect(whyText('signals', { visitor_signals: 1 })).toContain('1 signal at once')
})

describe('an answer', () => {
  it('is new until it was read', () => {
    expect(newAnswer({ role: 'visitor', request: null })).toBeNull()
    expect(newAnswer({ role: 'visitor', request: request({}) })).toBeNull()
    expect(newAnswer({ role: 'member', request: request({ state: 'approved', unseen: true }) })).toBe('approved')
    expect(newAnswer({ role: 'member', request: request({ state: 'approved' }) })).toBeNull()
    expect(newAnswer({ role: 'visitor', request: request({ state: 'declined', unseen: true }) })).toBe('declined')
  })
  it('is left out when the role was changed after it', () => {
    expect(newAnswer({ role: 'visitor', request: request({ state: 'approved', unseen: true }) })).toBeNull()
    expect(newAnswer({ role: 'member', request: request({ state: 'declined', unseen: true }) })).toBeNull()
  })
})
