import { expect, test } from 'vitest'
import type { AiState } from '../../api/types'
import { ending, tokenBody, whichToken } from './tokens'

const state = (own: Partial<NonNullable<AiState['own']>> | null) => ({
  own: own && { ending: 'abcd', model: '', used: true, used_at: null, outdated: false, until: '2026-01-01T12:00:00Z', ...own },
})

test('says with whose token the AI is asked', () => {
  expect(whichToken(state(null))).toBe('Token of the server')
  expect(whichToken(state({ used: false }))).toBe('Token of the server')
  expect(whichToken(state({}))).toBe('Your own token …abcd')
  expect(whichToken(state({ ending: '' }))).toBe('Your own token')
  expect(whichToken(state({ outdated: true }))).toBe('Enter your own token again')
})

test('what is sent and shown of a token', () => {
  expect(tokenBody(' sk-1\n', ' ')).toEqual({ token: 'sk-1', model: '' })
  expect(ending({ ending: 'abcd' })).toBe('…abcd')
  expect(ending({ ending: '' })).toBe('your token')
})
