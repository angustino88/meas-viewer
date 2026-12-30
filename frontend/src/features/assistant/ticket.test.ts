import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import { whichJira } from '../account/tokens'
import { useWorkspace } from '../workspace/store'
import { askAssistant, resetAssistant, useAssistant } from './assistant'
import { countsOf, linkedWith, questionAfter, questionFor } from './ticket'

beforeEach(() => useWorkspace.getState().reset())
afterEach(() => { vi.restoreAllMocks(); resetAssistant() })

it('proposes a question for a ticket', () => {
  expect(questionFor([{ key: 'ABC-1', title: 'Wheel locks' }])).toBe('What is the cause of the problem in ABC-1, “Wheel locks”?')
  expect(questionFor([{ key: 'ABC-1', title: '' }])).toBe('What is the cause of the problem in ABC-1?')
  expect(questionFor([{ key: 'ABC-1', title: 'x'.repeat(3000) }])).toHaveLength(2000)
  expect(questionFor([1, 2, 3].map((x) => ({ key: `ABC-${x}`, title: 'Any' })))).toBe('What is the cause of the problems in ABC-1, ABC-2 and ABC-3, and do they belong together?')
  expect(questionFor([])).toBe('')
})

const made = (key: string, ...others: string[]) => ({ key, title: `Title of ${key}`, url: '', status: '', text: '', comments: 0, changes: 0, others: others.map((x) => ({ key: x, title: '', status: '' })) })

it('changes only a question that nobody has written', () => {
  const [a, b] = [made('ABC-1'), made('ABC-2')]
  expect(questionAfter(' ', [], [a])).toBe(questionFor([a]))
  expect(questionAfter(questionFor([a]), [a], [a, b])).toBe(questionFor([a, b]))
  expect(questionAfter(questionFor([a]), [a], [])).toBe('')
  expect(questionAfter('Why?', [a], [a, b])).toBe('Why?')
})

it('offers the linked tickets that are not chosen yet', () => {
  expect(linkedWith([made('A-1', 'A-2', 'A-3'), made('A-2', 'A-1', 'A-3')]).map((x) => x.key)).toEqual(['A-3'])
})

it('says how much of the ticket there is', () => {
  expect(countsOf({ comments: 1, changes: 0 })).toBe('1 comment and no changes')
  expect(countsOf({ comments: 3, changes: 2 })).toBe('3 comments and 2 changes')
})

it('sends the tickets with one question only', async () => {
  const start = vi.spyOn(api, 'startAnalysis').mockResolvedValue({ id: 'a', steps: [] } as never)
  useAssistant.setState({ tickets: ['ABC-1'], ticket: 'ABC-2' })
  await askAssistant('m', null, 'Why?', [], undefined, ['ABC-1', 'ABC-2'])
  expect(start.mock.calls[0]![1].tickets).toEqual(['ABC-1', 'ABC-2'])
  expect(useAssistant.getState()).toMatchObject({ tickets: [], ticket: '' })
  await askAssistant('m', null, 'Why?')
  expect(start.mock.calls[1]![1]).not.toHaveProperty('tickets')
})

it('says in the account whether there is a token', () => {
  const own = { ending: '4711', email: '', outdated: false, until: '' }
  expect(whichJira({ allowed: true, own })).toBe('Your token …4711')
  expect(whichJira({ allowed: true, own: { ...own, outdated: true } })).toBe('Enter your token again')
  expect(whichJira({ allowed: true, own: null })).toBe('No token yet')
  expect(whichJira({ allowed: false, own: null })).toBe('Not possible without HTTPS')
})
