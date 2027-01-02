import { beforeEach, expect, it, vi } from 'vitest'
import type { Analysis } from '../../api/types'
import { answerOf, askingStep, forgetTyped, isAnswered, NOTHING, pointsAnswered, setAskBackMode, type, typedKey, useAskBackMode, useTyped } from './back'

vi.mock('../../api/client', () => ({ api: { saveSetting: vi.fn() }, ApiError: Error }))
beforeEach(() => useTyped.setState({}, true))

it('puts together what was clicked and typed', () => {
  expect(answerOf({ choice: 'At 12.3 s', text: ' but only when cold ', unknown: false })).toBe('At 12.3 s. but only when cold')
  expect(answerOf(NOTHING)).toBeNull()
  expect([NOTHING, { ...NOTHING, unknown: true }, { ...NOTHING, text: 'x' }].map(isAnswered)).toEqual([false, true, true])
})

it('forgets only the answers that were sent', () => {
  type(typedKey('a', 'E3', 0), { choice: 'x' })
  type(typedKey('a', 'E3', 0), { text: 'y' })
  type(typedKey('a', 'E5', 0), { text: 'z' })
  expect(useTyped.getState()['a E3 0']).toEqual({ choice: 'x', text: 'y', unknown: false })
  forgetTyped('a E3 ')
  expect(Object.keys(useTyped.getState())).toEqual(['a E5 0'])
})

it('knows the step that waits for the user', () => {
  const steps = [{ id: 'E1', state: 'done' }, { id: 'E2', state: 'waiting', questions: [{ question: 'Which one?' }] }]
  const of = (state: string) => askingStep({ state, steps } as unknown as Analysis)?.id
  expect([of('asking'), of('stopped')]).toEqual(['E2', undefined])
})

it('makes a question of the points that somebody has answered', () => {
  expect(pointsAnswered([{ point: 'Was the hose changed?', answer: ' Yes, in May ' }, { point: 'Other cars?', answer: ' ' }])).toBe('Continue with this:\n- “Was the hose changed?” Yes, in May')
  const long = pointsAnswered(Array.from({ length: 9 }, () => ({ point: 'p'.repeat(500), answer: 'a'.repeat(900) })))
  expect(long.length).toBeLessThanOrEqual(2000) // the most that the server takes
})

it('keeps when the assistant may ask back', () => {
  expect(useAskBackMode.getState().mode).toBe('needed')
  setAskBackMode('first')
  expect(useAskBackMode.getState().mode).toBe('first')
})
