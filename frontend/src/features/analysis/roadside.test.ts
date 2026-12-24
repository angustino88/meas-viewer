import { expect, it } from 'vitest'
import type { SurroundingsData, VehicleOptions } from '../../api/types'
import { dashes, edgeHeight, lineText, pointOf, sceneAt } from './surroundings'
import { NEW_SENSOR } from './vehicleMap'

const options = { objects_from: 3.65, objects_from_z: 0.2, lanes_from: 3.65, sensors: { cam: { ...NEW_SENSOR, x: 2, z: 1 }, radar: { ...NEW_SENSOR, x: 3.65 } } } as unknown as VehicleOptions
const TEXTS = ['Speed limit', '50 km/h', 'red yellow', 'front left', 'Predicted', 'Dashed', 'Guard rail', '0', 'Map', 'Give way', 'AMBER']
const MEANS = ['speed limit', '', 'red yellow', 'front left', 'predicted', 'dashed', 'guard rail', '', 'map', 'give way', 'yellow']
const all = (v: number | null) => [v, v, v]
const said = (text: string) => all(TEXTS.indexOf(text))
const scene = (more: Partial<SurroundingsData>, hidden: string[] = [], t = 0) =>
  sceneAt({ status: 'ready', t_ns: [0, 5e7, 1e8], objects: [], lanes: {}, signs: [], lights: [], spaces: {}, road: {}, limit: {}, health: {}, functions: {}, texts: TEXTS, means: MEANS, notes: [], ...more }, t, options, 10, hidden)

it('knows signs and lamps by what the server says they mean', () => {
  const kinds = (types: string[]) => types.map((x) => scene({ signs: [{ key: '1', type: said(x) }] }).signs[0]!.kind)
  expect(kinds(['Speed limit', 'Give way', 'Predicted'])).toEqual(['limit', 'yield', 'other'])
  const lamps = (color: string) => scene({ lights: [{ key: '1', color: said(color) }] }).lights[0]!.lamps
  expect([lamps('red yellow'), lamps('AMBER'), lamps('0')]).toEqual([['red', 'yellow'], ['yellow'], []])
})

it('puts signs and lights at their places', () => {
  const sign = { key: 'cam/2', id: all(21), type: said('Speed limit'), value: said('50 km/h'), distance_x: all(30), distance_y: all(-5), distance_z: all(1) }
  const light = { key: 'cam/1', color: said('red yellow'), distance_x: all(20), distance_y: all(-4), flashing: all(1) }
  const { signs, lights } = scene({ signs: [sign], lights: [light] })
  expect(signs[0]).toMatchObject({ key: '21', kind: 'limit', label: '50 km/h', x: 32, y: -5 })
  expect(signs[0]!.z).toBeCloseTo(2.32) // above the road, not above the sensor
  expect(signs[0]!.ahead).toBeCloseTo(28.35) // from the bumper
  expect(lights[0]).toMatchObject({ key: '1', lamps: ['red', 'yellow'], flashing: true, z: null })
  expect(scene({ signs: [sign], lights: [light] }, ['cam'])).toMatchObject({ signs: [], lights: [] })
  // Only read, without a place. A value of 0 says nothing about another sign.
  expect(scene({ signs: [{ key: '1', type: said('Give way'), value: said('0') }] }).signs[0]).toMatchObject({ kind: 'yield', label: '', x: null, ahead: null })
  expect(scene({ signs: [{ key: '1', distance_x: all(3), distance_y: all(3) }] }).signs).toEqual([]) // nobody knows what it is
})

it('says how the sensors are', () => {
  const { health, limits, roads } = scene({
    health: { radar: { blind: all(1), hot: all(0), count: all(3), yaw: all(0.35) }, cam: { blind: all(null) } },
    limit: { cam: { value: said('50 km/h'), source: said('Map'), confidence: all(0.8) } }, road: { cam: { curvature: all(-0.01) } },
  })
  expect(health).toEqual([{ sensor: 'radar', problems: ['is blind'], count: 3, facts: [['Turned by', '0.35°']] }])
  expect(limits).toEqual([{ sensor: 'cam', text: '50 km/h', from: 'Map, 80 %' }])
  expect(roads[0]!.facts).toEqual([['Curvature', '100 m radius to the right']])
})

it('draws the free space from the sensor on', () => {
  const points = [{ x: all(10), y: all(-3) }, { x: all(null), y: all(null) }, { x: all(12), y: all(3) }]
  expect(scene({ spaces: { cam: { points } } }).spaces).toEqual([{ sensor: 'cam', points: [{ x: 2, y: 0 }, { x: 12, y: -3 }, { x: 14, y: 3 }] }])
  expect(scene({ spaces: { cam: { points: points.slice(0, 2) } } }).spaces).toEqual([])
})

it('knows to which point of an object the sensor measures', () => {
  expect(['front', 'rear left', 'right', 'center', ''].map(pointOf)).toEqual([{ along: 0.5, aside: 0 }, { along: -0.5, aside: 0.5 }, { along: 0, aside: -0.5 }, { along: 0, aside: 0 }, null])
  const car = { key: 'radar/1', id: all(12), distance_x: all(20), distance_y: all(3), length: all(4), width: all(2), point: said('front left'), type: all(1) }
  const [one] = scene({ objects: [car] }).objects
  expect([one!.x, one!.y, one!.key, one!.slot]).toEqual([expect.closeTo(21.65), expect.closeTo(2), '12', '1']) // the rest of it is closer to us, and further to the right
  // Oncoming: its front left corner is on our right side of it.
  const [other] = scene({ objects: [{ ...car, heading: all(Math.PI) }] }).objects
  expect([other!.x, other!.y]).toEqual([expect.closeTo(25.65), expect.closeTo(4)])
})

it('shows what a sensor only guesses', () => {
  const [one] = scene({ objects: [{ key: 'radar/1', distance_x: all(20), distance_y: all(0), state: said('Predicted'), selected: all(1), ttc: all(2.5), existence: all(0.7), acceleration_x: all(-1.5), cycles: all(12) }] }).objects
  expect(one).toMatchObject({ predicted: true, selected: true, ttc: 2.5 })
  expect(one!.facts).toEqual(expect.arrayContaining([['Existence', '70 %'], ['Acceleration', '−1.5 m/s² ahead'], ['Known for', '12 cycles'], ['TTC', '2.5 s']]))
})

it('draws lines by their type, and the edges of the road', () => {
  const { lines } = scene({ lanes: {
    'cam/left': { offset: all(1.75), type: said('Dashed'), marking_width: all(0.12), range_start: all(5), range: all(30) },
    'cam/road_edge_right': { offset: all(-5), type: said('Guard rail'), range: all(20) },
  } })
  expect(lines[0]).toMatchObject({ side: 'left', dashed: true, width: 0.12, edge: null })
  expect([lines[0]!.points[0]!.x, lines[0]!.points.at(-1)!.x]).toEqual([7, 32])
  expect(lines[1]).toMatchObject({ dashed: false, guessed: false, edge: 0.75 })
  expect(['curb', 'guard rail', 'grass'].map(edgeHeight)).toEqual([0.12, 0.75, 0.04])
})

it('says when nobody knows whether a line is dashed', () => {
  const offset = all(1.75)
  const { lines } = scene({ lanes: { 'cam/left': { offset, type: said('Dashed') }, 'cam/right': { offset }, 'cam/next_left': { offset, type: said('Map'), color: said('Predicted') } } })
  expect(lines.map((x) => [x.dashed, x.guessed])).toEqual([[true, false], [false, true], [false, true]])
  expect(lines.map(lineText)).toEqual(['dashed', 'type unknown', 'type map unknown, predicted'])
})

it('keeps the dashes where they are on the road', () => {
  const points = Array.from({ length: 31 }, (_, x) => ({ x: x + 2, y: 0 }))
  const starts = (way: number) => dashes(points, way).map((x) => x[0]!.x + way)
  expect(dashes(points, 7)[0]).toEqual([{ x: 2, y: 0 }, { x: 3, y: 0 }, { x: 4, y: 0 }, { x: 5, y: 0 }])
  expect(starts(7)).toEqual([9, 18, 27, 36])
  expect(starts(8).slice(1)).toEqual([18, 27, 36]) // 1 m further, and they are still there
})

it('does not say that something stands when it can go across the road', () => {
  const walker = { key: 'radar/1', distance_x: all(20), distance_y: all(0), speed_x: all(-10) }
  const pace = (more: object) => scene({ objects: [{ ...walker, ...more }] }).objects[0]!.pace
  expect([pace({}), pace({ speed_y: all(0) }), pace({ speed_y: all(1.5) })]).toEqual([null, 0, 1.5])
})
