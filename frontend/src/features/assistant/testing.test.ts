import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import type { StandardTest, Verdict } from '../../api/types'
import { answered, changeOf, runTest, scoreOf, stopTest, useTesting } from './testing'

vi.mock('../../api/client', () => ({ api: { nextOfTest: vi.fn() }, ApiError: class extends Error { status = 404 } }))
const { ApiError } = await import('../../api/client')
const next = vi.mocked(api.nextOfTest)

const test = (verdicts: (Verdict | null)[], problem: string | null = null, wait = false) => {
  const count = (v: Verdict) => verdicts.filter((x) => x === v).length
  return { id: 't', questions: verdicts.length, verdicts: { right: count('right'), named: count('named'), wrong: count('wrong'), none: count('none') }, answers: verdicts.map((verdict) => ({ verdict })), problem, wait } as unknown as StandardTest & { wait: boolean }
}
beforeEach(() => { vi.useFakeTimers(); next.mockReset(); stopTest() })
afterEach(() => { vi.useRealTimers() })

it('counts only questions with an answer', () => {
  expect(scoreOf(test(['right', 'named', 'wrong', 'none', null]))).toBe('1 of 3 correct (33 %)')
  expect(answered(test(['right', 'none', null]))).toBe(2)
  expect(scoreOf(test(['none', null]))).toBe('No answer yet')
})

it('says what has changed', () => {
  expect(changeOf('right', 'named')).toBe('better')
  expect(changeOf('wrong', 'right')).toBe('worse')
  for (const [now, before] of [['right', 'right'], ['none', 'right'], ['right', null], [null, 'right']] as const) expect(changeOf(now, before)).toBeNull()
})

it('goes on until all have a verdict', async () => {
  next.mockResolvedValueOnce(test([null, null], null, true)).mockResolvedValueOnce(test(['right', null])).mockResolvedValueOnce(test(['right', 'wrong']))
  const run = runTest('w', 't')
  expect(useTesting.getState().id).toBe('t')
  await vi.runAllTimersAsync(); await run
  expect(next).toHaveBeenCalledTimes(3)
  expect(useTesting.getState().id).toBeNull()
})

it('waits for a person after a problem', async () => {
  next.mockResolvedValue(test([null], 'The AI cannot be reached.'))
  await runTest('w', 't')
  expect(next).toHaveBeenCalledTimes(1)
  expect(useTesting.getState().id).toBeNull()
})

it('tries again without a connection, and ends when the test is gone', async () => {
  next.mockRejectedValueOnce(new Error('No connection')).mockRejectedValueOnce(new (ApiError as unknown as new (m: string) => Error)('It was deleted.'))
  const run = runTest('w', 't')
  await vi.advanceTimersByTimeAsync(0)
  expect(useTesting.getState()).toEqual({ id: 't', lost: 'No connection' })
  await vi.runAllTimersAsync(); await run
  expect(useTesting.getState()).toEqual({ id: null, lost: 'It was deleted.' })
})

it('stops', async () => {
  let answer: (x: StandardTest & { wait: boolean }) => void = () => undefined
  next.mockReturnValueOnce(new Promise((done) => { answer = done }))
  const run = runTest('w', 't')
  stopTest()
  answer(test([null])); await run
  expect(next).toHaveBeenCalledTimes(1)
  expect(useTesting.getState().id).toBeNull()
})
