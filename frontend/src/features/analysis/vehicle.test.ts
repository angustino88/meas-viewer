import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, VehicleData } from '../../api/types'
import { useWorkspace } from '../workspace/store'
import { startPlay, stopPlay, usePlay } from './play'
import { canMove, chosenSignals, fitCamera, lengthText, namesOf, pointAt, poseAt, readout, roundLength, toScreen, trustOf, zoomAt } from './vehicle'

const data = (changes: Partial<VehicleData> = {}): VehicleData => ({
  status: 'ready', method: 'yaw_rate', methods: ['yaw_rate'], notes: [], stops: 2, offset: 0.2, gaps: 0, t_ns: [1e9, 2e9, 3e9, 4e9], x: [0, 10, null, 20], y: [0, 0, null, 10],
  heading: [0, 1, 1, 2], values: {}, wheel: [0.1, 0.2, 0.3, null], braking: [false, true, true, false], backwards: null, ...changes,
})

it('moves the car evenly between two points', () => {
  expect(poseAt(data(), 1.5e9)).toEqual({ x: 5, y: 0, heading: 0.5, wheel: 0.1, braking: false, backwards: false, index: 0 })
  expect(poseAt(data(), 2e9)).toMatchObject({ x: 10, y: 0, braking: true, wheel: 0.2 })
  // Next to a gap it stays, and inside nobody knows where it is.
  expect(poseAt(data(), 2.5e9)).toMatchObject({ x: 10, y: 0 })
  expect(poseAt(data(), 3.5e9)).toBeNull()
  expect(poseAt(data(), 4e9)).toMatchObject({ x: 20, y: 10, wheel: 0 })
})

it('knows the position a little before the first sample, but not long before', () => {
  expect(poseAt(data(), 0.5e9)).toMatchObject({ x: 0, y: 0 })
  expect(poseAt(data({ t_ns: [5e9, 6e9, 7e9, 8e9] }), 1e9)).toBeNull()
  expect(poseAt(data(), 9e9)).toBeNull()
  expect(poseAt(data({ t_ns: [] }), 0)).toBeNull()
})

const size = { width: 400, height: 200 }

it('shows the whole path, with y upwards', () => {
  const camera = fitCamera(data(), size.width, size.height)
  const [a, b] = [toScreen(camera, size, 0, 0), toScreen(camera, size, 20, 10)]
  expect(a.left).toBeLessThan(b.left)
  expect(a.top).toBeGreaterThan(b.top)
  for (const p of [a, b]) { expect(p.left).toBeGreaterThanOrEqual(40); expect(p.left).toBeLessThanOrEqual(360); expect(p.top).toBeGreaterThanOrEqual(40); expect(p.top).toBeLessThanOrEqual(160) }
  // A car that stands, or has no position, still gives a picture.
  expect(fitCamera({ x: [3, 3], y: [4, 4] }, 400, 200)).toMatchObject({ x: 3, y: 4, scale: 8 })
  expect(fitCamera({ x: [null], y: [null] }, 400, 200).scale).toBeGreaterThan(0)
})

it('zooms around the pointer', () => {
  const before = { x: 5, y: 5, scale: 10 }
  const after = zoomAt(before, size, 300, 50, 2)
  const there = { x: 5 + 100 / 10, y: 5 + 50 / 10 }
  expect(after.scale).toBe(20)
  expect(toScreen(after, size, there.x, there.y)).toEqual({ left: 300, top: 50 })
})

it('finds the point under the pointer', () => {
  const camera = { x: 10, y: 5, scale: 10 }
  const at = toScreen(camera, size, 20, 10)
  expect(pointAt(data(), camera, size, at.left + 5, at.top - 5)).toBe(3)
  expect(pointAt(data(), camera, size, at.left, at.top + 40)).toBeNull()
})

it('uses round lengths', () => {
  expect(roundLength(1)).toBe(100)
  expect(roundLength(12)).toBe(10)
  expect(roundLength(0.05)).toBe(2000)
  expect([roundLength(60), 50, 2000].map(lengthText)).toEqual(['2 m', '50 m', '2 km'])
})

it('writes values as in the graph', () => {
  expect(readout(1, { 1: 'Pressed' }, '')).toBe('Pressed')
  expect(readout(54.123456, null, 'km/h', 4)).toBe('54.12 km/h')
  expect(readout(null, null, 'V')).toBe('–')
})

it('says how far the path can be trusted', () => {
  expect(trustOf(data())).toContain('Sensor error of 0.20 °/s, measured at 2 stops')
  expect(trustOf(data({ stops: 1 }))).toContain('at one stop,')
  expect(trustOf(data({ offset: null, stops: 0 }))).toContain('is not removed')
  expect(trustOf(data({ method: 'gps' }))).not.toContain('error grows')
})

const signal = (id: string) => ({ id, name: id.toUpperCase() })
const groups = [{ name: 'M', source: 'CAN 1', signals: [signal('v'), signal('lat')] }] as unknown as Group[]

it('uses only signals that still exist', () => {
  const chosen = chosenSignals({ speed: 'v', brake: 'gone' }, groups)
  expect([...chosen.keys()]).toEqual(['speed'])
  expect(namesOf({ speed: 'v', brake: 'gone' }, groups)).toEqual({ speed: { name: 'V', group: 'M', source: 'CAN 1' } })
  expect(canMove(chosen)).toBe(true)
  expect(canMove(chosenSignals({ latitude: 'lat' }, groups))).toBe(false)
})

let next: ((now: number) => void) | null = null
beforeEach(() => {
  vi.stubGlobal('requestAnimationFrame', (f: (now: number) => void) => { next = f; return 1 })
  vi.stubGlobal('cancelAnimationFrame', () => { next = null })
  vi.spyOn(performance, 'now').mockReturnValue(0)
  stopPlay()
  usePlay.setState({ speed: 1 })
  useWorkspace.getState().reset()
  useWorkspace.getState().setDuration(10e9)
  useWorkspace.getState().setProbe('p1', 2e9)
})
const p1 = () => useWorkspace.getState().probes!.p1
const draw = (now: number) => { const f = next!; next = null; f(now) }

it('plays as fast as it was recorded, or faster', () => {
  startPlay()
  draw(100)
  expect(p1()).toBe(2.1e9)
  usePlay.setState({ speed: 5 })
  draw(200)
  expect(p1()).toBe(2.6e9)
  expect(useWorkspace.getState().dragging).toBe(true)
  stopPlay()
  expect(useWorkspace.getState().dragging).toBe(false)
  expect(usePlay.getState().playing).toBe(false)
})

it('does not jump after the tab was hidden, and stops at the end', () => {
  startPlay()
  draw(60_000)
  expect(p1()).toBe(2.25e9)
  useWorkspace.getState().setProbe('p1', 9.9e9)
  stopPlay()
  startPlay()
  draw(60_200)
  expect(p1()).toBe(10e9)
  expect(usePlay.getState().playing).toBe(false)
  startPlay() // from the beginning again
  expect(p1()).toBe(0)
})

it('leaves P1 to the user', () => {
  startPlay()
  draw(100)
  useWorkspace.getState().setProbe('p1', 7e9, true)
  draw(200)
  expect(p1()).toBe(7e9)
  expect(usePlay.getState().playing).toBe(false)
})
