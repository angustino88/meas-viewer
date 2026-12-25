import { beforeEach, expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { useWorkspace } from './store'
import { around, isOutOfSight, onlyPart } from './where'

const S = 10 ** 9
const full = { start: 0, end: 6000 * S }
const late = { start: 5990 * S, end: 6000 * S }
const store = useWorkspace.getState
const plot = (...ids: string[]) => ids.forEach((id) => store().add({ id, name: id, unit: '' } as SignalInfo, { id: 'g', name: 'g' } as Group))

beforeEach(() => { store().reset(); store().setDuration(full.end) })

it('finds the part with data only when it is hard to see in the whole recording', () => {
  expect(onlyPart([late], full)).toEqual(around(late))
  expect(onlyPart([late, { start: 0, end: S }], full)).toBeNull() // at both ends
  expect(onlyPart([{ start: 0, end: 600 * S }], full)).toBeNull()
  expect(onlyPart([{ start: 5, end: 5 }], full)).toBeNull() // one sample is a dot everywhere
  expect(onlyPart([], full)).toBeNull()
})

it('knows what cannot be seen', () => {
  expect(isOutOfSight(late, full)).toBe(true) // too narrow
  expect(isOutOfSight(late, { start: 0, end: 100 * S })).toBe(true)
  expect(isOutOfSight(late, around(late))).toBe(false)
  expect(isOutOfSight(late, { start: 5992 * S, end: 5993 * S })).toBe(false)
  expect(isOutOfSight({ start: S, end: S }, full)).toBe(false)
  expect(isOutOfSight({ start: S, end: S }, late)).toBe(true)
})

it('goes to the data when a signal is drawn, and one step back shows everything', () => {
  plot('a')
  store().setSpans({ a: late })
  const { view, probes } = store()
  expect(view!.end).toBe(full.end)
  expect(view!.start).toBeGreaterThan(5989 * S)
  expect(probes!.p1).toBeGreaterThan(view!.start)
  store().back()
  expect(store().view).toEqual(full)
  plot('b')
  store().setSpans({ b: late })
  expect(store().view).toEqual(full) // the user wanted that
})

it('stays where the user is', () => {
  const view = { start: S, end: 2 * S }
  store().setView(view)
  store().setProbe('p1', S)
  plot('a')
  store().setSpans({ a: late })
  expect(store().view).toEqual(view)
  expect(store().probes!.p1).toBe(S)
})

it('includes signals that are read later, but does not zoom out for them', () => {
  plot('a', 'b', 'c')
  store().setSpans({ a: late })
  store().setSpans({ b: { start: 5980 * S, end: 5985 * S } })
  const { view, history } = store()
  expect(view!.start).toBeLessThan(5980 * S)
  expect(history).toHaveLength(1)
  store().setSpans({ c: full })
  expect(store().view).toEqual(view)
})
