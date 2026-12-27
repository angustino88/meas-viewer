import { expect, test } from 'vitest'
import type { AiState } from '../../api/types'
import { ending, tokenBody, whichToken } from './tokens'

const state = (own: Partial<NonNullable<AiState['own']>> | null): AiState => ({
  available: true, model: 'm', host: 'ai.example.com', own: own && { ending: 'abcd', model: '', used: true, outdated: false, ...own },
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
