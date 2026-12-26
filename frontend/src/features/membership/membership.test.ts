import { describe, expect, it } from 'vitest'
import type { MembershipRequest } from '../../api/types'
import { buttonText, newAnswer } from './membership'

const request = (x: Partial<MembershipRequest>): MembershipRequest => ({ state: 'waiting', reason: 'Tests', answer: '', unseen: false, created_at: '2026-12-01T10:00:00Z', decided_at: null, ...x })

describe('the button next to the name', () => {
  it('is only there for visitors', () => {
    expect(buttonText({ role: 'visitor', request: null })).toBe('Become a member')
    expect(buttonText({ role: 'visitor', request: request({}) })).toBe('Membership requested')
    expect(buttonText({ role: 'visitor', request: request({ state: 'declined' }) })).toBe('Become a member')
    expect(buttonText({ role: 'member', request: request({ state: 'approved' }) })).toBeNull()
    expect(buttonText({ role: 'admin', request: null })).toBeNull()
  })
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
