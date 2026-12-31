import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { drawnIn } from '../graph/scaling'
import { clampRange, isResting, lanesInOrder, lockedIn, MOST_SIGNALS, useWorkspace } from './store'

const group = { id: 'g', name: 'Group' } as Group
const signal = (id: string) => ({ id, name: id }) as SignalInfo
const s = () => useWorkspace.getState()

beforeEach(() => s().reset())

it('keeps ranges inside the recording', () => {
  const full = { start: 0, end: 1000 }
  expect(clampRange({ start: -200, end: 300 }, full)).toEqual({ start: 0, end: 500 })
  expect(clampRange({ start: 900, end: 1200 }, full)).toEqual({ start: 700, end: 1000 })
  expect(clampRange({ start: -50, end: 5000 }, full)).toEqual(full)
  expect(clampRange({ start: 500, end: 501 }, full)).toEqual({ start: 500, end: 600 })
})

it('zooms around the pointer', () => {
  s().setDuration(1000)
  s().zoom(0.5, 200)
  expect(s().view).toEqual({ start: 100, end: 600 })
  s().fit()
  expect(s().view).toEqual({ start: 0, end: 1000 })
})

it('grows the full view with the recording but leaves a zoomed view alone', () => {
  s().setDuration(1000)
  s().setDuration(2000)
  expect(s().view).toEqual({ start: 0, end: 2000 })
  s().setView({ start: 100, end: 300 })
  s().setDuration(4000)
  expect(s().view).toEqual({ start: 100, end: 300 })
})

it('never repaints a signal when another one is removed', () => {
  for (const id of ['a', 'b', 'c']) s().add(signal(id), group)
  s().remove('b')
  expect([s().signals.a!.color, s().signals.c!.color]).toEqual([0, 2])
  s().add(signal('d'), group)
  expect(s().signals.d!.color).toBe(1)
})

it('moves signals between charts and drops empty charts', () => {
  for (const id of ['a', 'b', 'c']) s().add(signal(id), group)
  s().move(['b'], s().panes[0]!.id)
  expect(s().panes.map((p) => p.signals)).toEqual([['a', 'b'], ['c']])
  s().overlay()
  expect(s().panes.map((p) => p.signals)).toEqual([['a', 'b', 'c']])
  s().stack()
  expect(s().panes).toHaveLength(3)
})

it('limits probes to the recording', () => {
  s().setDuration(1000)
  s().setProbe('p2', 5000)
  expect(s().probes).toEqual({ p1: 250, p2: 1000 })
})

it('goes back through earlier views, one step per gesture', () => {
  vi.useFakeTimers()
  s().setDuration(1000)
  vi.advanceTimersByTime(1000)
  for (let i = 0; i < 5; i++) { s().zoom(0.9, 0); vi.advanceTimersByTime(20) } // one wheel turn
  vi.advanceTimersByTime(1000)
  s().setView({ start: 100, end: 300 })
  s().back()
  expect(s().view!.end).toBeLessThan(700)
  s().back()
  expect(s().view).toEqual({ start: 0, end: 1000 })
  s().back()
  expect(s().view).toEqual({ start: 0, end: 1000 })
  vi.useRealTimers()
})

it('moves the view after a probe that has left it', () => {
  s().setDuration(10_000)
  s().setView({ start: 0, end: 1000 })
  s().setProbe('p1', 1050)
  s().showProbe()
  expect(s().view).toEqual({ start: 150, end: 1150 })
  s().setProbe('p1', 1100)
  s().showProbe()
  expect(s().view).toEqual({ start: 150, end: 1150 })
})

it('forgets the selection when its signal is removed', () => {
  s().add(signal('a'), group)
  expect(s().active).toBe('a')
  s().remove('a')
  expect(s().active).toBeNull()
})

it('draws many signals in one lane, each color equally often, up to the limit', () => {
  const many = Array.from({ length: 600 }, (_, i) => ({ signal: { id: `m${i}`, name: '', unit: '', kind: 'numeric' } as never, group: { id: 'g', name: 'G' } as never }))
  const s = useWorkspace.getState()
  s.reset()
  s.addMany(many.slice(0, 32))
  s.addMany(many.slice(0, 32)) // already there
  expect(useWorkspace.getState().panes).toHaveLength(1)
  const colors = Object.values(useWorkspace.getState().signals).map((x) => `${x.color}${x.style.line}`)
  expect(new Set(colors).size).toBe(16)
  expect(colors.filter((c) => c === colors[0])).toHaveLength(2)
  s.addMany(many)
  expect(Object.keys(useWorkspace.getState().signals)).toHaveLength(500)
})

it('moves several signals together and keeps their order', () => {
  const s = useWorkspace.getState
  s().reset()
  const item = (id: string) => ({ signal: { id, name: id, unit: '', kind: 'numeric' } as never, group: { id: 'g', name: 'G' } as never })
  s().addMany(['a', 'b', 'c', 'd'].map(item))
  s().move(['b', 'd'], null)
  expect(s().panes.map((p) => p.signals)).toEqual([['a', 'c'], ['b', 'd']])
  s().addMany(['e', 'f'].map(item), s().panes[0]!.id)
  expect(s().panes.map((p) => p.signals)).toEqual([['a', 'c', 'e', 'f'], ['b', 'd']])
  s().move(['c', 'b', 'gone'], s().panes[1]!.id) // b is there already
  expect(s().panes.map((p) => p.signals)).toEqual([['a', 'e', 'f'], ['b', 'd', 'c']])
})

it('shows and hides signals without removing them', () => {
  const s = useWorkspace.getState
  s().reset()
  s().addMany(['a', 'b', 'c'].map((id) => ({ signal: { id, name: id, unit: '', kind: 'numeric' } as never, group: { id: 'g', name: 'G' } as never })))
  s().setVisible(['a', 'b'], false)
  expect(Object.values(s().signals).filter((x) => !x.visible).map((x) => x.id)).toEqual(['a', 'b'])
  expect(s().panes.flatMap((p) => p.signals)).toHaveLength(3)
  s().setVisible(['a', 'b'], true)
  expect(Object.values(s().signals).every((x) => x.visible)).toBe(true)
})

it('puts lanes with nothing ticked behind the others, and keeps their place', () => {
  for (const id of ['a', 'b', 'c', 'd']) s().add(signal(id), group)
  const order = () => lanesInOrder(s()).flatMap((p) => p.signals).join('')
  s().setVisible(['a', 'c'], false)
  expect(order()).toBe('bdac')
  s().select('b')
  s().selectNext(1) // follows what is on the screen
  expect(s().active).toBe('d')
  s().swapPanes(s().panes[1]!.id, s().panes[3]!.id) // b and d, which are next to each other on the screen
  expect(order()).toBe('dbac')
  s().setVisible(['a', 'c'], true)
  expect(order()).toBe('adcb')
})

it('brings removed signals back to their place, one command after the other', () => {
  s().addMany(['a', 'b', 'c'].map((id) => ({ signal: signal(id), group })))
  s().add(signal('d'), group)
  s().add(signal('e'), group)
  const lanes = s().panes.map((p) => p.signals)
  const colors = Object.values(s().signals).map((x) => [x.id, x.color]).sort()
  s().remove('b')
  s().remove('d', 'a')
  s().clear()
  expect(s().panes).toEqual([])
  s().restore()
  expect(s().panes.map((p) => p.signals)).toEqual([['c'], ['e']])
  s().restore()
  expect(s().panes.map((p) => p.signals)).toEqual([['a', 'c'], ['d'], ['e']])
  s().restore()
  expect(s().panes.map((p) => p.signals)).toEqual(lanes)
  expect(Object.values(s().signals).map((x) => [x.id, x.color]).sort()).toEqual(colors)
  s().restore()
  expect(s().panes.map((p) => p.signals)).toEqual(lanes)
})

it('does not bring back what is drawn again, or no longer exists', () => {
  s().addMany(['a', 'b'].map((id) => ({ signal: signal(id), group })))
  s().remove('a')
  s().add(signal('a'), group)
  s().restore()
  expect(Object.keys(s().signals).sort()).toEqual(['a', 'b'])
  s().remove('a', 'b')
  s().removeGroups(new Set())
  expect(s().removed).toEqual([])
  s().remove('unknown')
  expect(s().removed).toEqual([])
})

describe('people who can see only some signals at once', () => {
  const items = (n: number, from = 0) => Array.from({ length: n }, (_, i) => ({ signal: { id: `v${from + i}`, name: `v${from + i}`, unit: '', kind: 'numeric' } as never, group: { id: 'g', name: 'G' } as never }))
  const s = useWorkspace.getState
  beforeEach(() => { useWorkspace.setState({ most: 3, refused: 0 }); s().reset() })
  afterEach(() => useWorkspace.setState({ most: MOST_SIGNALS }))
  const count = () => Object.keys(s().signals).length

  it('keeps the limit when a recording is closed', () => expect(s().most).toBe(3))

  it('adds all or none, and says that more were wanted', () => {
    s().addMany(items(4))
    expect([count(), s().refused]).toEqual([0, 1])
    s().addMany(items(3))
    s().addMany(items(3)) // they are there already
    expect([count(), s().refused]).toEqual([3, 1])
    const [one] = items(1, 9)
    s().add(one!.signal, one!.group)
    expect([count(), s().refused]).toEqual([3, 2])
    s().remove('v0')
    s().add(one!.signal, one!.group)
    expect([count(), s().refused]).toEqual([3, 2])
  })

  it('locks what is too much of a view of others, and frees it when there is room', () => {
    useWorkspace.setState({ most: MOST_SIGNALS })
    s().addMany(items(3))
    s().addMany(items(2, 3))
    expect(lockedIn(s()).size).toBe(0)
    useWorkspace.setState({ most: 3 })
    const second = s().panes[1]!
    expect([...lockedIn(s())]).toEqual(['v3', 'v4'])
    expect(isResting(second, s())).toBe(true)
    expect(drawnIn(s(), ['v2', 'v3'])).toEqual(['v2'])
    s().remove('v0')
    expect([...lockedIn(s())]).toEqual(['v4'])
    expect(isResting(s().panes[1]!, s())).toBe(false)
    s().restore() // nothing is lost
    expect(count()).toBe(5)
  })
})

it('takes only the signals away that another version of a file does not have', () => {
  for (const id of ['a', 'b']) s().add(signal(id), group)
  s().add(signal('c'), { id: 'other', name: 'Not listed' } as Group)
  s().remove('b')
  s().restore()
  s().refresh([{ ...group, signals: [{ ...signal('a'), unit: 'mph' }] } as Group])
  expect(Object.keys(s().signals)).toEqual(['a', 'c'])
  expect(s().signals.a!.unit).toBe('mph')
  expect(s().panes.flatMap((p) => p.signals)).toEqual(['a', 'c'])
})
