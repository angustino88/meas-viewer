import { expect, test } from 'vitest'
import type { AiDay, AiState, TokenServer } from '../../api/types'
import { aboutToken, alwaysWrites, ending, howManyTokens, inLastDays, howToBegin, limitReached, needsToken, savedFor, tokenBody, usedText, whichToken } from './tokens'

const AIS = ['ai.example.com', 'Other AI'].map((name) => ({ name, host: name, model: 'm', takes_own: true, sign_in: false }))
const COPILOT = { name: 'GitHub Copilot', host: 'GitHub', model: 'auto', takes_own: true, sign_in: true }
const state = (own: Partial<NonNullable<AiState['own']>> | null, uses: AiState['uses'] = 'own', providers = AIS.slice(0, 1)) => ({
  available: true, uses, providers,
  own: own && { ending: 'abcd', provider: 'ai.example.com', model: '', used_at: null, outdated: false, until: '2026-01-01T12:00:00Z', ...own },
})

test('says with whose token the AI is asked', () => {
  expect(whichToken(state(null))).toBe('Enter a personal token')
  expect(whichToken(state(null, 'server'))).toBe('Meadas token')
  expect(whichToken(state({}, 'server'))).toBe('Meadas token')
  expect(whichToken(state({}, 'team'))).toBe('Team token')
  expect(whichToken(state({}))).toBe('Personal token …abcd')
  expect(whichToken(state({ ending: '' }))).toBe('Personal token')
  expect(whichToken(state({ outdated: true }))).toBe('Enter your personal token again')
  expect(whichToken(state({ provider: 'Other AI' }, 'own', AIS))).toBe('Personal token …abcd, Other AI')
})

test('knows when somebody has to enter a token first', () => {
  expect([state(null), state({ outdated: true })].map(needsToken)).toEqual([true, true])
  expect([undefined, state({}), state(null, 'server'), { ...state(null), available: false }].map(needsToken)).toEqual([false, false, false, false])
})

test('a sign-in with GitHub has no letters of a token', () => {
  expect(whichToken(state({ provider: 'GitHub Copilot', ending: '' }, 'own', [COPILOT]))).toBe('GitHub Copilot')
  expect(whichToken(state({ provider: 'GitHub Copilot', ending: '', outdated: true }, 'own', AIS))).toBe('Enter your personal token again')
  const shared = { kind: 'server' as const, host: 'ai.example.com', model: 'm' }
  expect(howToBegin({ providers: [COPILOT], shared: null })).toMatchObject({ title: 'Sign in with GitHub first', button: 'Sign in with GitHub' })
  expect(howToBegin({ providers: [...AIS, COPILOT], shared })).toEqual({ title: 'Enter a personal token for the AI, or sign in with GitHub, first', about: 'It is used only for your questions. You can also select the Meadas token.', button: 'Select an AI' })
  expect(howToBegin({ providers: [{ ...AIS[0]!, takes_own: false }, COPILOT], shared }).button).toBe('Sign in with GitHub')
  expect(howToBegin({ providers: AIS, shared: null })).toEqual({ title: 'Enter a personal token for the AI first', about: 'It is used only for your questions.', button: 'Enter a token' })
})

test('says why the Meadas token does not answer any more in this month', () => {
  const month = (used: number, limit: number | null, left: number | null) => ({ uses: 'server' as const, month: { currency: 'EUR', used, limit, left, request: null } })
  expect([month(9, 10, null), month(10, 10, 5), month(9, null, 0), month(9, null, null)].map(limitReached)).toEqual([null, 'person', 'team', null])
  expect([{ ...month(10, 10, 0), uses: 'own' as const }, { uses: 'server' as const, month: null }].map(limitReached)).toEqual([null, null])
})

test('what is sent and shown of a token', () => {
  expect(tokenBody('Other AI', ' sk-1\n', ' ')).toEqual({ provider: 'Other AI', token: 'sk-1', model: '' })
  expect(ending({ ending: 'abcd' })).toBe('…abcd')
  expect(ending({ ending: '' })).toBe('your token')
})

const day = (day: string, questions: number, prompt_tokens: number, answer_tokens = 0): AiDay => ({ day, questions, prompt_tokens, answer_tokens, failed: 0, uncounted: 0, seconds: 1 })

test('adds up what the own token has used', () => {
  // Over the end of a month and a change of the clocks. There is no row for the days without a question.
  const history = [day('2026-03-02', 1, 5), day('2026-03-26', 2, 100, 10), day('2026-03-27', 3, 1000), day('2026-04-01', 4, 200_000, 34_000)]
  const tokens = (days: number) => { const x = inLastDays(history, days); return [x.questions, x.prompt_tokens + x.answer_tokens] }
  expect(tokens(1)).toEqual([4, 234_000])
  expect(tokens(6)).toEqual([7, 235_000])
  expect(tokens(7)).toEqual([9, 235_110])
  expect(tokens(30)).toEqual([9, 235_110])
  expect(tokens(31)).toEqual([10, 235_115])
  expect(usedText(inLastDays(history, 1))).toBe('234K tokens')
  expect(usedText(day('2026-04-01', 0, 0))).toBe('0 tokens')
  expect(usedText(day('2026-04-01', 1, 0))).toBe('1 request')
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
  expect(aboutToken(server('a', { works: false }, { allowed: false }))).toBe('No longer used')
  expect(aboutToken(server('a', null, { allowed: false }))).toBe('Not possible without HTTPS')
  expect(howManyTokens([server('a')])).toBe('None yet')
  expect(howManyTokens([server('a'), server('b', {})])).toBe('1 entered')
  expect(howManyTokens([server('a', {}), server('b', { works: false })])).toBe('Enter a token again')
})

test('knows which tokens can always write', () => {
  expect(alwaysWrites(server('github.com'))).toBe(false)
  expect(alwaysWrites(server('https://example.atlassian.net', null, { service: 'jira', cloud: true }))).toBe(false)
  expect(alwaysWrites(server('https://jira.example.com/server01', null, { service: 'jira' }))).toBe(true)
})

test('finds the saved token for a repository', () => {
  const all = [server('github.com', {}), server('bitbucket.org'), server('git.example.com:8443', {}), server('https://github.com', {}, { service: 'jira' })]
  for (const x of ['https://github.com/a/b', 'github.com/a/b', 'https://www.github.com/a/b', 'git@github.com:a/b.git', 'git clone https://ann@github.com/a/b.git']) expect(savedFor(all, x)?.address).toBe('github.com')
  expect(savedFor(all, 'https://git.example.com:8443/scm/a/b.git')?.address).toBe('git.example.com:8443')
  expect(savedFor(all, 'ssh://git@git.example.com:7999/a/b.git')?.address).toBe('git.example.com:8443')
  for (const x of ['', 'https://bitbucket.org/a/b', 'https://github.com.example.com/a/b', 'https://git.example.com/a/b']) expect(savedFor(all, x)).toBeUndefined()
})
