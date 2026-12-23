import { beforeEach, expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { useWorkspace } from '../workspace/store'
import { directionOf } from './pan'
import { currentY } from './scales'
import { grab } from './scaling'

const state = () => useWorkspace.getState()
const signal = (id: string, unit: string) => ({ signal: { id, name: id, unit, discrete: false, value_table: null } as unknown as SignalInfo, group: { id: 'g', name: 'G' } as Group })
let lane = ''

beforeEach(() => {
  state().reset()
  state().setDuration(10_000)
  state().addMany([signal('u', 'V'), signal('i', 'A')])
  lane = state().panes[0]!.id
  currentY.clear()
  currentY.set(`${lane}|unit:V`, [0, 100])
  currentY.set(`${lane}|unit:A`, [-10, 10])
  state().setView({ start: 4000, end: 6000 })
})

it('goes sideways, up and down, or both', () => {
  expect(directionOf(2, 3)).toBeNull()
  expect(directionOf(-30, 8)).toEqual({ x: true, y: false })
  expect(directionOf(8, 30)).toEqual({ x: false, y: true })
  expect(directionOf(20, -20)).toEqual({ x: true, y: true })
})

it('moves the view with the pointer, from where it was grabbed', () => {
  const move = grab(lane)
  move(0.05, 0.01)
  move(0.1, 0.25)
  expect(state().view).toEqual({ start: 3800, end: 5800 })
  expect(state().yRanges).toEqual({ [`${lane}|unit:V`]: [25, 125], [`${lane}|unit:A`]: [-5, 15] })
  move(5, null) // not beyond the recording
  expect(state().view).toEqual({ start: 0, end: 2000 })
})

it('moves only the selected signals up and down in single-signal mode', () => {
  state().select('i')
  useWorkspace.setState({ single: true })
  grab(lane)(null, -0.5)
  expect(state().view).toEqual({ start: 4000, end: 6000 })
  expect(state().yRanges).toEqual({ [`${lane}|unit:A`]: [-20, 0] })
})
