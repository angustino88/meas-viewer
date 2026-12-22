import { expect, it } from 'vitest'
import type { Group } from '../../api/types'
import { closestPoint, limits, pairOf, type Plot } from './xy'

const groups = [{ signals: ['a', 'b', 'c'].map((id) => ({ id })) }] as unknown as Group[]
const pair = (...args: [Parameters<typeof pairOf>[0], string[], string[]]) => { const { x, y } = pairOf(...args, groups); return [x?.id, y?.id] }

it('takes the signals from the graph until the user chooses', () => {
  expect(pair({ x: null, y: null }, [], ['a', 'b'])).toEqual(['a', 'b'])
  expect(pair({ x: null, y: null }, ['c', 'a'], ['a', 'b'])).toEqual(['c', 'a'])
  expect(pair({ x: 'a', y: null }, [], ['a', 'b'])).toEqual(['a', 'b'])
  expect(pair({ x: 'gone', y: 'b' }, [], ['a', 'b'])).toEqual(['a', 'b'])
  expect(pair({ x: null, y: null }, [], ['a'])).toEqual(['a', undefined])
})

it('leaves space around the values, also around a constant', () => {
  expect(limits([0, 100])).toEqual([-4, 104])
  expect(limits([5, 5])).toEqual([4.5, 5.5])
  expect(limits([0])).toEqual([-1, 1])
})

it('finds the point below the pointer', () => {
  const plot: Plot = { left: 0, top: 0, width: 100, height: 100, x: [0, 10], y: [0, 10] }
  const data = { x: [1, 5, 9], y: [1, 5, 9] }
  expect(closestPoint(data, plot, 52, 49)).toBe(1)
  expect(closestPoint(data, plot, 90, 90)).toBeNull()
})
