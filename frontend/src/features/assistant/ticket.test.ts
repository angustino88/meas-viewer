import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import { whichJira } from '../account/tokens'
import { useWorkspace } from '../workspace/store'
import { askAssistant, resetAssistant, useAssistant } from './assistant'
import { countsOf, questionFor } from './ticket'

beforeEach(() => useWorkspace.getState().reset())
afterEach(() => { vi.restoreAllMocks(); resetAssistant() })

it('proposes a question for a ticket', () => {
  expect(questionFor({ key: 'ABC-1', title: 'Wheel locks' })).toBe('What is the cause of the problem in ABC-1, “Wheel locks”?')
  expect(questionFor({ key: 'ABC-1', title: '' })).toBe('What is the cause of the problem in ABC-1?')
  expect(questionFor({ key: 'ABC-1', title: 'x'.repeat(3000) })).toHaveLength(2000)
})

it('says how much of the ticket there is', () => {
  expect(countsOf({ comments: 1, changes: 0 })).toBe('1 comment and no changes')
  expect(countsOf({ comments: 3, changes: 2 })).toBe('3 comments and 2 changes')
})

it('sends the ticket with one question only', async () => {
  const start = vi.spyOn(api, 'startAnalysis').mockResolvedValue({ id: 'a', steps: [] } as never)
  useAssistant.setState({ ticket: 'ABC-1' })
  await askAssistant('m', null, 'Why?', [], undefined, ' ABC-1 ')
  expect(start.mock.calls[0]![1].ticket).toBe('ABC-1')
  expect(useAssistant.getState().ticket).toBe('')
  await askAssistant('m', null, 'Why?')
  expect(start.mock.calls[1]![1]).not.toHaveProperty('ticket')
})

it('says in the account whether there is a token', () => {
  const own = { ending: '4711', email: '', outdated: false, until: '' }
  expect(whichJira({ allowed: true, own })).toBe('Your token …4711')
  expect(whichJira({ allowed: true, own: { ...own, outdated: true } })).toBe('Enter your token again')
  expect(whichJira({ allowed: true, own: null })).toBe('No token yet')
  expect(whichJira({ allowed: false, own: null })).toBe('Not possible without HTTPS')
})
