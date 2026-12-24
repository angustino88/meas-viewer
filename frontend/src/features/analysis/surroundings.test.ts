import { expect, it } from 'vitest'
import type { RoadUser, SurroundingsData, VehicleOptions } from '../../api/types'
import { NOTHING } from './roadside'
import { aheadText, heightText, nameOf, paceText, placeText, sceneAt, type Seen, sideText, speedText, spread, together } from './surroundings'
import { NEW_SENSOR } from './vehicleMap'

const options: VehicleOptions = {
  wheelbase: 2.7, ratio: 15, yaw_right: false, steering_right: false, acceleration_right: false, path: 'auto', track: 1.55, wheel_radius: 0.32, speed_signal: false, objects_right: false, objects_ground: false, objects_center: false, objects_from: 3.65, objects_from_z: 0.2, lanes_right: false, lanes_from: 3.65, sensors: {},
}
const data = (objects: RoadUser[], lanes: SurroundingsData['lanes'] = {}): SurroundingsData => ({ status: 'ready', t_ns: [0, 5e7, 1e8], objects, lanes, signs: [], lights: [], spaces: {}, road: {}, limit: {}, health: {}, functions: {}, texts: [], means: [], notes: [] })
const user = (x: (number | null)[], more: Partial<RoadUser> = {}): RoadUser => ({ key: '1', distance_x: x, distance_y: [2, 2, 2], ...more })

it('puts a car where it is, behind its closest side', () => {
  const car = user([23.65, 24.65, 25.65], { length: [4, 4, 4], type: [1, 1, 1], speed_x: [-2, -2, -2] })
  const [seen] = sceneAt(data([car]), 2.5e7, options, 10).objects
  expect(seen).toMatchObject({ name: 'Car', length: 4, width: 1.8, y: 2, speed: '29 km/h' })
  expect(seen!.x).toBeCloseTo(24.15 + 2)
  expect(seen!.ahead).toBeCloseTo(20.5) // as the radar sent it
  expect(sceneAt(data([car]), 0, { ...options, objects_center: true }, 10).objects[0]!.x).toBe(23.65)
  // What drives behind us is seen from its front.
  expect(sceneAt(data([user([-10, -10, -10], { type: [2, 2, 2] })]), 0, options, 0).objects[0]).toMatchObject({ name: 'Truck', x: -15, length: 10 })
})

it('does not fly from one object to the next, and forgets those that are gone', () => {
  expect(sceneAt(data([user([20, 60, null])]), 2.5e7, { ...options, objects_center: true }, 0).objects[0]!.x).toBe(20)
  expect(sceneAt(data([user([20, 20, null])]), 1e8, options, 0).objects).toEqual([])
  expect(sceneAt(data([user([20, 20, 20])]), 5e9, options, 0)).toEqual({ objects: [], lines: [], groups: [], mounted: [], ...NOTHING })
  const near = sceneAt(data([user([50, 50, 50], { key: '1' }), user([10, 10, 10], { key: '2' })]), 0, options, 0).objects
  expect(near.map((o) => o.key)).toEqual(['2', '1'])
})

it('says how others move on the road', () => {
  expect(speedText(-10, 0, 10, false)).toBe('stands')
  expect(speedText(-10, null, 10, false)).toBe('stands or crosses')
  expect(speedText(-25, null, 10, false)).toBe('54 km/h')
  expect(speedText(10, null, 10, true)).toBe('36 km/h')
  expect(speedText(-10, 1.5, 10, false)).toBe('5 km/h, crossing')
  expect(speedText(-3, null, null, false)).toBe('−11 km/h relative')
  expect(speedText(null, null, 10, false)).toBe('')
})

it('says that a car comes towards us only until it has passed', () => {
  const sensors = { radar: { ...NEW_SENSOR, x: 0, objects_center: true } }
  const text = (x: number, speed_x: number, own: number | null = 10, speed_y = 0) =>
    paceText(sceneAt(data([{ ...user([x, x, x], { type: [1, 1, 1], speed_x: Array(3).fill(speed_x), speed_y: Array(3).fill(speed_y) }), key: 'radar/1' }]), 0, { ...options, sensors }, own).objects[0]!)
  expect(text(30, -25)).toBe('54 km/h, coming towards you')
  expect(text(2, -25)).toBe('54 km/h, going the other way') // beside
  expect(text(-30, -25)).toBe('54 km/h, going the other way')
  expect(text(-30, 5)).toBe('54 km/h') // drives behind us
  expect([text(30, -10), text(30, -10, 10, 5), text(30, -25, null)]).toEqual(['stands', '18 km/h, crossing', '−90 km/h relative'])
})

it('draws lines as far as the camera sees', () => {
  const [line] = sceneAt(data([], { left: { offset: [2, 2, 2], angle: [0, 0, 0], curvature: [0.01, 0.01, 0.01], range: [20, 20, 20] }, right: { offset: [null, null, null] } }), 0, options, 0).lines
  expect(line!.side).toBe('left')
  expect(line!.points).toHaveLength(21)
  expect(line!.points[0]).toEqual({ x: 3.65, y: 2 })
  expect(line!.points[20]!.y).toBeCloseTo(4) // 2 + 0.01 / 2 * 20²
})

const sensors = {
  left_radar: { ...NEW_SENSOR, x: 3.4, y: 0.8, yaw: 90, objects_center: true },
  front_camera: { ...NEW_SENSOR, x: 2 },
}
const same = (v: number) => [v, v, v]

it('puts what a turned sensor sees at its place around the car', () => {
  // 5 m in front of a radar that looks to the left, and 2 m to its right: this is ahead for the car.
  const one = { ...user(same(5), { type: same(1), heading: same(0), speed_x: same(3), speed_y: same(-4) }), key: 'left_radar/7', distance_y: same(-2) }
  const scene = sceneAt(data([one]), 0, { ...options, sensors }, 10)
  const [seen] = scene.objects
  expect(seen).toMatchObject({ sensor: 'left_radar', key: '7', ahead: expect.closeTo(0.85) }) // it stands sideways, so half its width counts
  expect([seen!.x, seen!.y, seen!.heading]).toEqual([expect.closeTo(5.4), expect.closeTo(5.8), expect.closeTo(Math.PI / 2)])
  expect(seen!.speed).toBe('52 km/h') // 4 m/s faster than the car, and 3 m/s to the left
  expect(placeText(seen!)).toBe('0.9 m ahead, 5.8 m left')
  // One part of the speed alone cannot be turned.
  expect(sceneAt(data([{ ...one, speed_y: undefined }]), 0, { ...options, sensors }, 10).objects[0]!.speed).toBe('')
  expect(scene.mounted).toEqual([{ sensor: 'left_radar', x: 3.4, y: 0.8, z: 0.2, yaw: Math.PI / 2 }, { sensor: 'front_camera', x: 2, y: 0, z: 0.2, yaw: 0 }])
  // The closest side, from the bumper: 2 + 11.65 - 3.65
  const camera = sceneAt(data([{ ...user(same(11.65)), key: 'front_camera/1' }]), 0, { ...options, sensors }, 0).objects[0]!
  expect(camera.ahead).toBeCloseTo(10)
  expect(sceneAt(data([one]), 0, { ...options, sensors }, 10, ['left_radar'])).toMatchObject({ objects: [], mounted: [{ sensor: 'front_camera' }] })
  const line = sceneAt(data([], { 'left_radar/left': { offset: same(1), range: same(3) } }), 0, { ...options, sensors }, 0).lines[0]!
  expect(line).toMatchObject({ sensor: 'left_radar', side: 'left' })
  expect([line.points[3]!.x, line.points[3]!.y]).toEqual([expect.closeTo(2.4), expect.closeTo(3.8)])
})

it('knows what several sensors see as the same thing', () => {
  const seen = (sensor: string, x: number, y: number, more: Partial<Seen> = {}): Seen => ({ sensor, key: '1', name: 'Car', round: false, x, y, length: 4, width: 1.8, height: 1.5, measured: {}, up: 0, middle: null, from: null, slot: '1', predicted: false, selected: false, ttc: null, facts: [], moves: null, pace: null, heading: null, ahead: x - 5.65, side: y, speed: '', oncoming: false, ...more })
  const [a, b, c] = [seen('radar', 30, 0), seen('camera', 31.5, 0.5), seen('corner', 30.5, 0.2)]
  expect(together([a, b, c])).toHaveLength(1)
  expect(spread([a, b, c])).toBeCloseTo(Math.hypot(1.5, 0.5))
  expect(spread([a])).toBe(0)
  expect(together([a, seen('camera', 30, 3.5)])).toHaveLength(2) // the next lane
  expect(together([a, seen('radar', 30.5, 0)])).toHaveLength(2) // one sensor does not see a thing twice
  // Two cars one behind the other: the closest ones belong together.
  const close = together([a, seen('radar', 32.5, 0, { key: '2' }), b, seen('camera', 33, 0, { key: '2' })])
  expect(close.map((g) => g.map((o) => `${o.sensor} ${o.key}`).sort())).toEqual([['camera 1', 'radar 1'], ['camera 2', 'radar 2']])
  // A radar does not know how long the truck is. Its back is at the same place.
  const truck = together([seen('radar', 30, 0, { name: 'Object' }), seen('camera', 36, 0, { name: 'Truck', length: 16 })])
  expect(truck).toHaveLength(1)
  expect(nameOf(truck[0]!)).toBe('Truck')
})

it('gives a sensor that does not know the type or the size what the others know', () => {
  // Both see a pedestrian 9 m ahead. The radar measures to the middle, and does not say what it is.
  const both = { radar: { ...NEW_SENSOR, objects_center: true }, camera: { ...NEW_SENSOR } }
  const at = (key: string, x: number, more: Partial<RoadUser> = {}) => ({ ...user(same(x), more), key })
  const see = (...o: RoadUser[]) => sceneAt(data(o), 0, { ...options, sensors: both }, 0)
  const walker = see(at('radar/1', 9), at('camera/1', 8.75, { type: same(5) })).groups[0]!
  expect(spread(walker)).toBeCloseTo(0) // not 1.75 m, half the length of a car
  expect(walker.map((o) => [o.length, o.round, o.height])).toEqual([[0.5, true, 1.8], [0.5, true, 1.8]])
  // A measured length counts more than the usual one of a truck. The back of the truck stays where the camera sees it.
  const truck = see(at('radar/1', 26, { type: same(2), length: same(12) }), at('camera/1', 20, { type: same(2) })).groups[0]!
  const camera = truck.find((o) => o.sensor === 'camera')!
  expect([camera.length, camera.x, camera.ahead]).toEqual([12, expect.closeTo(29.65), expect.closeTo(20)])
  // Alone, everything stays as it is.
  expect(see(at('radar/1', 9)).groups[0]![0]).toMatchObject({ length: 4, round: false })
})

it('knows how far things are that stand sideways', () => {
  const both = { radar: { ...NEW_SENSOR, objects_center: true }, camera: { ...NEW_SENSOR } }
  const at = (key: string, x: number, more: Partial<RoadUser> = {}) => ({ ...user(same(x), more), key })
  const see = (...o: RoadUser[]) => sceneAt(data(o), 0, { ...options, sensors: both }, 0).groups
  const train = { type: same(2), length: same(18), width: same(3) }
  const [across, back, slanted] = [Math.PI / 2, Math.PI, Math.PI / 6].map((x) => ({ ...train, heading: same(x) }))
  const ahead = (x: Partial<RoadUser>) => see(at('radar/1', 13, x))[0]![0]!.ahead
  expect(ahead(across!)).toBeCloseTo(13 - 1.5) // half its width. The sensor is at the bumper
  expect(ahead(train)).toBeCloseTo(13 - 9)
  expect(ahead(back!)).toBeCloseTo(13 - 9)
  expect(ahead(slanted!)).toBeCloseTo(13 - 9 * Math.cos(Math.PI / 6) - 1.5 * Math.sin(Math.PI / 6)) // to its closest corner
  // A pedestrian is round.
  expect(see(at('radar/1', 13, { type: same(5), heading: same(Math.PI / 4) }))[0]![0]!.ahead).toBeCloseTo(12.75)
  // The camera measures to the closest side. What it says is what is shown.
  const seen = see(at('camera/1', 11.5, across))[0]![0]!
  expect([seen.x, seen.ahead]).toEqual([expect.closeTo(3.65 + 13), expect.closeTo(11.5)])
  // It does not know the direction, but the radar does. Then both say the same.
  const pair = see(at('radar/1', 13, across), at('camera/1', 11.5, train))
  expect(pair).toHaveLength(1)
  expect(pair[0]!.map((o) => [o.ahead, o.heading])).toEqual([[expect.closeTo(11.5), Math.PI / 2], [expect.closeTo(11.5), Math.PI / 2]])
  expect(spread(pair[0]!)).toBeCloseTo(0)
})

it('knows how high something is', () => {
  const high = { cam: { ...NEW_SENSOR, z: 0.98 } } // 1.3 m above the road
  const one = (more: Partial<RoadUser>, key = 'cam/1') => sceneAt(data([{ ...user(same(20), { type: same(1), ...more }), key }]), 0, { ...options, sensors: high }, 0).objects[0]!
  expect(one({})).toMatchObject({ height: 1.5, up: 0 }) // stands on the road
  expect(heightText(one({}))).toBe('') // it is not measured
  expect(heightText(one({ height: same(1.62) }))).toBe('1.6 m high')
  const bridge = one({ type: same(0), height: same(1), distance_z: same(4.2) })
  expect(bridge.up).toBeCloseTo(5)
  expect(heightText(bridge)).toBe('1.0 m high, 5.0 m above the road')
  expect(one({ height: same(1.6), distance_z: same(-0.9) }).up).toBe(0) // never below the road
  expect(one({ height: same(1), distance_z: same(3) }, '1').up).toBeCloseTo(3.02) // without a name: from objects_from_z
})

it('writes distances', () => {
  expect([aheadText(22.13), aheadText(-3.04), sideText(3.5), sideText(-1.2), sideText(0.01)]).toEqual(['22 m ahead', '3.0 m behind', '3.5 m left', '1.2 m right', ''])
})
