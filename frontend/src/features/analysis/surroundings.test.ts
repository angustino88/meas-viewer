import { expect, it } from 'vitest'
import type { RoadUser, SurroundingsData, VehicleOptions } from '../../api/types'
import { aheadText, sceneAt, sideText, speedText } from './surroundings'

const options: VehicleOptions = {
  wheelbase: 2.7, ratio: 15, yaw_right: false, steering_right: false, path: 'auto', track: 1.55, wheel_radius: 0.32, speed_signal: false, objects_right: false, objects_ground: false, objects_center: false, objects_from: 3.65, lanes_right: false, lanes_from: 3.65,
}
const data = (objects: RoadUser[], lanes: SurroundingsData['lanes'] = {}): SurroundingsData => ({ status: 'ready', t_ns: [0, 5e7, 1e8], objects, lanes, notes: [] })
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
  expect(sceneAt(data([user([20, 20, 20])]), 5e9, options, 0)).toEqual({ objects: [], lines: [] })
  const near = sceneAt(data([user([50, 50, 50], { key: '1' }), user([10, 10, 10], { key: '2' })]), 0, options, 0).objects
  expect(near.map((o) => o.key)).toEqual(['2', '1'])
})

it('says how others move on the road', () => {
  expect(speedText(-10, 0, 10, false)).toBe('stands')
  expect(speedText(-10, null, 10, false)).toBe('stands or crosses')
  expect(speedText(-25, null, 10, false)).toBe('54 km/h, coming towards you')
  expect(speedText(10, null, 10, true)).toBe('36 km/h')
  expect(speedText(-10, 1.5, 10, false)).toBe('5 km/h, crossing')
  expect(speedText(-3, null, null, false)).toBe('−11 km/h relative')
  expect(speedText(null, null, 10, false)).toBe('')
})

it('draws lines as far as the camera sees', () => {
  const [line] = sceneAt(data([], { left: { offset: [2, 2, 2], angle: [0, 0, 0], curvature: [0.01, 0.01, 0.01], range: [20, 20, 20] }, right: { offset: [null, null, null] } }), 0, options, 0).lines
  expect(line!.side).toBe('left')
  expect(line!.points).toHaveLength(21)
  expect(line!.points[0]).toEqual({ x: 3.65, y: 2 })
  expect(line!.points[20]!.y).toBeCloseTo(4) // 2 + 0.01 / 2 * 20²
})

it('writes distances', () => {
  expect([aheadText(22.13), aheadText(-3.04), sideText(3.5), sideText(-1.2), sideText(0.01)]).toEqual(['22 m ahead', '3.0 m behind', '3.5 m left', '1.2 m right', ''])
})
