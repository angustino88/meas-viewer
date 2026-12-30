import { expect, test } from 'vitest'
import type { AiState, TokenServer } from '../../api/types'
import { aboutToken, ending, howManyTokens, savedFor, tokenBody, whichToken } from './tokens'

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

const server = (address: string, own: Partial<NonNullable<TokenServer['own']>> | null = null, more: Partial<TokenServer> = {}): TokenServer => ({
  service: 'git', address, host: address, cloud: false, allowed: true, can_keep: true, ...more,
  own: own && { ending: '4711', email: '', kept: true, created_at: '', used_at: '', until: null, works: true, ...own },
})

test('says what there is for a server', () => {
  expect(aboutToken(server('a'))).toBe('No token')
  expect(aboutToken(server('a', {}))).toBe('…4711, in all your browsers')
  expect(aboutToken(server('a', { kept: false, ending: '' }))).toBe('Entered, until you sign out')
  expect(aboutToken(server('a', { works: false }))).toBe('Enter it again')
  expect(aboutToken(server('a', { works: false }, { allowed: false }))).toBe('Not used any more')
  expect(aboutToken(server('a', null, { allowed: false }))).toBe('Not possible without HTTPS')
  expect(howManyTokens([server('a')])).toBe('None yet')
  expect(howManyTokens([server('a'), server('b', {})])).toBe('1 entered')
  expect(howManyTokens([server('a', {}), server('b', { works: false })])).toBe('Look at one again')
})

test('finds the saved token for a repository', () => {
  const all = [server('github.com', {}), server('bitbucket.org'), server('git.example.com:8443', {}), server('https://github.com', {}, { service: 'jira' })]
  for (const x of ['https://github.com/a/b', 'github.com/a/b', 'https://www.github.com/a/b', 'git@github.com:a/b.git', 'git clone https://ann@github.com/a/b.git']) expect(savedFor(all, x)?.address).toBe('github.com')
  expect(savedFor(all, 'https://git.example.com:8443/scm/a/b.git')?.address).toBe('git.example.com:8443')
  expect(savedFor(all, 'ssh://git@git.example.com:7999/a/b.git')?.address).toBe('git.example.com:8443')
  for (const x of ['', 'https://bitbucket.org/a/b', 'https://github.com.example.com/a/b', 'https://git.example.com/a/b']) expect(savedFor(all, x)).toBeUndefined()
})
