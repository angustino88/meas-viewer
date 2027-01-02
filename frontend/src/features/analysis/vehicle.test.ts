import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, VehicleData, VehicleSetup } from '../../api/types'
import { useWorkspace } from '../workspace/store'
import { autoStep, startPlay, stepPlay, stopPlay, usePlay } from './play'
import { adjustText, cameraAround, canMove, chosenSignals, firstOffered, fitCamera, knownInputs, lengthText, messageParts, namesOf, offeredNames, ownSpeed, pointAt, partOf, poseAt, readout, ROLE_GROUPS, ROLES, roundLength, toGround, toScreen, trustOf, zoomAt } from './vehicle'

const data = (changes: Partial<VehicleData> = {}): VehicleData => ({
  status: 'ready', duration_ns: 3e9, method: 'yaw_rate', methods: ['yaw_rate'], notes: [], stops: 2, offset: 0.2, gaps: 0, t_ns: [1e9, 2e9, 3e9, 4e9], x: [0, 10, null, 20], y: [0, 0, null, 10],
  heading: [0, 1, 1, 2], values: {}, instruments: {}, telltales: { trunk: [true, true, false, false], hood: [false, false, true, true] }, speed: null, from_wheels: false, scale: null, helped: null, slips: { wheel_speed_fl: [false, true, false, false] }, wheel: [0.1, 0.2, 0.3, null], braking: [false, true, true, false], backwards: null, lamps: { left: [false, true, false, true], low_beam: [true, true, true, true] }, ...changes,
})

it('shows each value of the car in exactly one group', () => {
  expect(ROLE_GROUPS.flatMap((g) => g.roles.map((x) => x.role)).sort()).toEqual(ROLES.map((x) => x.role).sort())
  expect(ROLE_GROUPS.every((g) => g.roles.length)).toBe(true)
})

it('remembers who has suggested a signal, for the learned signals', () => {
  const setup = { known: false, signals: { speed: 'v', gear: 'g', 'object.1.type': 'a', 'object.2.type': 'b' }, learned: { speed: 2, 'object.1.type': 1, 'object.2.type': 1 }, adjust: {} } as unknown as VehicleSetup
  const offered = firstOffered(setup)
  expect(offered).toMatchObject({ speed: { id: 'v', by: 'memory', people: 2 }, gear: { id: 'g', by: 'name' } })
  expect(firstOffered({ ...setup, known: true })).toEqual({}) // those are the own choice
  expect(knownInputs(offered, setup.signals)).toEqual([{ input: 'speed', people: 2 }, { input: 'object.{n}.type', people: 1 }])
  expect(knownInputs(offered, { speed: 'another', gear: 'g' })).toEqual([])
  const groups = [{ name: 'M', source: 'CAN 1', signals: [{ id: 'v', name: 'Speed' }, { id: 'g', name: 'Gear' }] }] as unknown as Group[]
  expect(offeredNames(offered, groups)).toMatchObject({ speed: { name: 'Speed', group: 'M', source: 'CAN 1', by: 'memory' }, gear: { name: 'Gear', by: 'name' } })
})

it('shows the names of signals in a message, and only the end of a very long one', () => {
  const long = `_g_${'PerObjectMapping_'.repeat(6)}._m_value._0_._m_Predicted`
  const parts = messageParts(`radar: Say what the numbers of ${long} mean. Speed2 is not used.`, ['Speed', long, 'Speed2', ''])
  expect(parts.map((x) => x.name)).toEqual([undefined, long, undefined, 'Speed2', undefined])
  expect(parts[1]!.text).toHaveLength(44)
  expect(parts[1]!.text).toMatch(/^….*_m_value\._0_\._m_Predicted$/)
  expect(parts[3]!.text).toBe('Speed2')
  expect(messageParts('No signal', [])).toEqual([{ text: 'No signal' }])
  expect(messageParts('', ['Speed'])).toEqual([])
})

it('moves the car evenly between two points', () => {
  expect(poseAt(data(), 1.5e9)).toEqual({ x: 5, y: 0, heading: 0.5, wheel: 0.1, braking: false, backwards: false, slips: [], lamps: ['low_beam'], open: ['trunk'], way: 5, speed: null, index: 0 })
  expect(poseAt(data(), 2e9)).toMatchObject({ x: 10, y: 0, braking: true, wheel: 0.2, slips: ['wheel_speed_fl'], lamps: ['left', 'low_beam'] })
  // Next to a gap it stays, and inside nobody knows where it is.
  expect(poseAt(data(), 2.5e9)).toMatchObject({ x: 10, y: 0 })
  expect(poseAt(data(), 3.5e9)).toBeNull()
  // The car can brake without the pedal, and only the lamp says so.
  expect(poseAt(data({ lamps: { brake_light: [true, false, false, false] } }), 1.5e9)).toMatchObject({ braking: true })
  expect(poseAt(data({ lamps: { brake_light: [true, false, false, false] } }), 2e9)).toMatchObject({ braking: false })
  expect(poseAt(data(), 4e9)).toMatchObject({ x: 20, y: 10, wheel: 0 })
})

it('says how fast the own car drives', () => {
  const at = (speed: number[] | null, backwards: boolean[] | null = null) => ownSpeed(poseAt(data({ speed, backwards }), 1e9)!)
  expect([at([8.33, 0, 0, 0]), at([0, 0, 0, 0]), at(null)]).toEqual(['30 km/h', '0 km/h', null])
  expect(at([-1.4, 0, 0, 0], [true, false, false, false])).toBe('5 km/h backwards')
  expect(at([-0.01, 0, 0, 0], [true, false, false, false])).toBe('0 km/h') // it stands in reverse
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

it('turns the picture, so that the road ahead is to the right', () => {
  const pose = { x: 100, y: 50, heading: Math.PI / 2, wheel: 0, braking: false, backwards: false, slips: [], lamps: [], open: [], index: 0, way: 0, speed: null } // to the north
  const camera = cameraAround(pose, size, 10)
  const at = (x: number, y: number) => { const p = toScreen(camera, size, x, y); return [Math.round(p.left), Math.round(p.top)] }
  expect(at(100, 50)).toEqual([88, 100]) // left of the middle
  expect(at(100, 60)).toEqual([188, 100]) // 10 m ahead
  expect(at(98, 50)).toEqual([88, 80]) // 2 m to the left is up
  // Pixels become metres again, and zooming keeps the place under the pointer.
  const by = toGround(camera, 100, -20)
  expect([by.x, by.y].map((v) => Math.round(v * 10) / 10)).toEqual([-2, 10])
  const closer = zoomAt(camera, size, 188, 80, 2)
  const p = toScreen(closer, size, 98, 60)
  expect([Math.round(p.left), Math.round(p.top)]).toEqual([188, 80])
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
  expect(trustOf(data({ from_wheels: true }))).toContain('From the wheels and yaw rate')
  expect(trustOf(data({ method: 'all', from_wheels: true, scale: 1 / 1.012 }))).toBe('GPS and the sensors of the car together, with the speed from the wheels. GPS shows that this speed is 1.2 % too high, which is corrected.')
  expect(trustOf(data({ method: 'all', scale: 1, from_wheels: true, helped: 2.04 }))).toContain('For 2.0 s, the speed is derived from the acceleration, because the wheels provided no valid value.')
  expect(trustOf(data({ method: 'lateral', helped: 0.02 }))).toMatch(/^From speed and the acceleration to the side.*time\.$/)
  expect(trustOf(data({ method: 'all', scale: 1 }))).toBe('GPS and the sensors of the car together, with the speed from the speed signal.')
  expect(trustOf(data({ method: 'gps' }))).not.toContain('error grows')
})

const signal = (id: string) => ({ id, name: id.toUpperCase() })
const groups = [{ name: 'M', source: 'CAN 1', signals: [signal('v'), signal('lat')] }] as unknown as Group[]

it('uses only signals that still exist', () => {
  const chosen = chosenSignals({ speed: 'v', brake: 'gone' }, groups)
  expect([...chosen.keys()]).toEqual(['speed'])
  expect(namesOf({ signals: { speed: 'v', brake: 'gone' }, adjust: {} }, groups)).toEqual({ speed: { name: 'V', group: 'M', source: 'CAN 1' } })
  const adjust = { speed: { factor: 0.5, offset: -1, unit: 'm/s', values: {} } }
  expect(namesOf({ signals: { speed: 'v' }, adjust }, groups).speed).toMatchObject({ adjust: { factor: 0.5 } })
  expect(adjustText(adjust.speed)).toBe('× 0.5, − 1, in m/s')
  // The car and what is around it are asked for one by one.
  const all = { signals: { speed: 'v', 'object.1.distance_x': 'lat', 'object.2.distance_x': 'gone' }, adjust }
  expect(partOf(all, groups, false)).toEqual({ signals: { speed: 'v' }, adjust })
  expect(partOf(all, groups, true)).toEqual({ signals: { 'object.1.distance_x': 'lat' }, adjust: {} })
  expect(canMove(chosen)).toBe(true)
  expect(canMove(chosenSignals({ latitude: 'lat' }, groups))).toBe(false)
  expect(canMove(chosenSignals({ wheel_speed_rl: 'v', wheel_speed_rr: 'lat' }, groups))).toBe(true)
  expect(canMove(chosenSignals({ wheel_speed_rl: 'v', wheel_speed_fr: 'lat' }, groups))).toBe(false)
})

let next: ((now: number) => void) | null = null
beforeEach(() => {
  vi.stubGlobal('requestAnimationFrame', (f: (now: number) => void) => { next = f; return 1 })
  vi.stubGlobal('cancelAnimationFrame', () => { next = null })
  vi.spyOn(performance, 'now').mockReturnValue(0)
  stopPlay()
  usePlay.setState({ speed: 1, step: null })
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

it('plays only to the end of a video, and turns the page there', () => {
  useWorkspace.setState({ view: { start: 2e9, end: 3e9 } })
  startPlay(3.3e9)
  draw(200)
  draw(400)
  usePlay.setState({ speed: 5 })
  draw(550)
  expect(p1()).toBe(3.15e9)
  const { view } = useWorkspace.getState()
  expect([view!.start, view!.end].map((t) => t / 1e9)).toEqual([expect.closeTo(3.05), expect.closeTo(4.05)])
  draw(800)
  expect(p1()).toBe(3.3e9)
  expect(usePlay.getState().playing).toBe(false)
})

it('turns the page while it plays, also when P1 begins outside of the view', () => {
  const view = () => { const { start, end } = useWorkspace.getState().view!; return [start / 1e9, end / 1e9] }
  useWorkspace.setState({ view: { start: 6e9, end: 7e9 } })
  startPlay()
  expect(view()).toEqual([1.9, 2.9])
  usePlay.setState({ speed: 5 })
  draw(170)
  expect([p1(), view()]).toEqual([2.85e9, [1.9, 2.9]])
  draw(190)
  expect([p1(), view()]).toEqual([2.95e9, [2.85, 3.85]])
})

it('leaves P1 to the user', () => {
  startPlay()
  draw(100)
  useWorkspace.getState().setProbe('p1', 7e9, true)
  draw(200)
  expect(p1()).toBe(7e9)
  expect(usePlay.getState().playing).toBe(false)
})

it('steps by a part of the visible time, or by the chosen step', () => {
  expect([1, 10, 70, 300, 3600].map((s) => autoStep({ start: 0, end: s * 1e9 }))).toEqual([0.02, 0.2, 1, 5, 50])
  stepPlay(1) // all 10 s are visible
  expect(p1()).toBe(2.2e9)
  usePlay.setState({ step: 5 })
  stepPlay(1)
  expect(p1()).toBe(7.2e9)
  stepPlay(-1)
  stepPlay(-1) // not before the start
  expect(p1()).toBe(0)
  stepPlay(1, 'p2') // the video can follow P2
  expect(p1()).toBe(0)
  expect(useWorkspace.getState().probes!.p2).toBeGreaterThan(0)
})
