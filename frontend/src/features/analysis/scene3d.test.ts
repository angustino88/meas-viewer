import { Box3, Mesh, MeshBasicMaterial, Ray, Vector3 } from 'three'
import { expect, it } from 'vitest'
import { band, car, fading, type Kind, look, openDoors, other, SIZE, smooth, softBand } from './models3d'
import { CAMERAS, drivenAt, hitsOf, inside, shapeOf, signSize } from './scene3d'
import { FRONT, REAR, type Seen } from './surroundings'

const gray = look('#aaaaaa')
const seen = (more: Partial<Seen> = {}): Seen => ({
  sensor: 'radar', key: '1', name: 'Car', round: false, x: 20, y: 0, length: 4.5, width: 1.8, height: 1.5, measured: {}, up: 0, middle: null, from: null, slot: '1', predicted: false, selected: false, ttc: null, facts: [], moves: null, pace: null, heading: null, ahead: 14, side: 0, speed: '', oncoming: false, ...more,
})

it('has models with the size that is used for scaling them, and that stand on the road', () => {
  for (const kind of Object.keys(SIZE) as Kind[]) {
    const { min, max } = new Box3().setFromObject(other(kind, gray), true)
    expect(min.z, kind).toBeCloseTo(0, 1)
    expect(max.z, kind).toBeCloseTo(SIZE[kind][2], 1)
    if (kind === 'person') continue // arms and legs move
    // The mirrors are not a part of the size, as in OSI.
    expect([min.x, max.x].map((x) => Math.abs(Math.abs(x) - SIZE[kind][0] / 2) < 0.12), kind).toEqual([true, true])
    expect([min.y, max.y].map((y) => Math.abs(Math.abs(y) - SIZE[kind][1] / 2) < 0.13), kind).toEqual([true, true])
  }
})

it('has the own car around its rear axle, with four wheels at the right places', () => {
  const { group, front, wheels, lamps } = car(gray)
  const { min, max } = new Box3().setFromObject(group, true)
  expect([min.x, max.x]).toEqual([expect.closeTo(REAR, 1), expect.closeTo(FRONT, 1)])
  expect(front).toHaveLength(2)
  expect(lamps.length).toBeGreaterThan(1)
  const at = Object.fromEntries(wheels.map(({ place, tyre }) => [place, tyre[0]!.parent!.position]))
  expect([at.fl!.x > 2, at.fl!.y > 0, at.rr!.x, at.rr!.y < 0]).toEqual([true, true, 0, true])
})

it('opens the doors outwards, and the trunk and the hood upwards', () => {
  const own = car(gray, true)
  const size = () => new Box3().setFromObject(own.group, true)
  const closed = size()
  const whole = new Box3().setFromObject(car(gray).group, true) // the same car, only in parts
  for (const side of ['x', 'y', 'z'] as const) expect([closed.min[side], closed.max[side]]).toEqual([expect.closeTo(whole.min[side], 2), expect.closeTo(whole.max[side], 2)])
  // The open hood is hardly higher than the roof, so it is measured on its own.
  const top = () => new Box3().setFromObject(own.doors.hood!, true).max.z
  const low = top()
  const grows = (open: Parameters<typeof openDoors>[1]) => { openDoors(own, open); const now = size(); return [now.max.y - closed.max.y > 0.5, closed.min.y - now.min.y > 0.5, now.max.z - closed.max.z > 0.3 || top() - low > 0.4] }
  expect(grows(['door_fl'])).toEqual([true, false, false])
  expect(grows(['door_rl'])).toEqual([true, false, false])
  expect(grows(['door_fr', 'door_rr'])).toEqual([false, true, false])
  expect(grows(['trunk'])).toEqual([false, false, true])
  expect(grows(['hood'])).toEqual([false, false, true])
  expect(grows([])).toEqual([false, false, false])
  expect(own.inside.visible).toBe(false)
})

it('has smooth curves that stay between their points', () => {
  const f = smooth([[0, 1], [1, 2], [2, 2], [4, 0]])
  expect([f(-1), f(0), f(1), f(1.5), f(4), f(9)]).toEqual([1, 1, 2, 2, 0, 0])
  const all = Array.from({ length: 41 }, (_, i) => f(i / 10))
  expect([Math.min(...all), Math.max(...all)]).toEqual([0, 2])
})

it('hides the own car only when one looks from inside of it', () => {
  const [x, y, z] = CAMERAS.driver.view.from
  expect(inside({ x: x!, y: y!, z: z! })).toBe(true)
  for (const { view: { from } } of [CAMERAS.behind, CAMERAS.side, CAMERAS.above]) expect(inside({ x: from[0]!, y: from[1]!, z: from[2]! })).toBe(false)
})

it('draws signs that are far away larger than they are, so that they can be read', () => {
  const pixels = 1000 // 0.6 m are 60 pixels in 10 m, and 12 in 50 m
  expect(signSize(0.6, 10, pixels)).toBe(0.6)
  expect(signSize(0.6, 50, pixels)).toBeCloseTo(2) // 40 pixels
  expect(signSize(0.6, 500, pixels)).toBeCloseTo(2.4) // not larger than a house
})

it('draws what the sensor that knows the type sees, in its size', () => {
  const truck = shapeOf([seen({ name: 'Object' }), seen({ sensor: 'camera', name: 'Truck', length: 15, width: 2.5, height: 3.4 })])
  expect(truck).toMatchObject({ kind: 'truck', scale: [1.5, 1, 1], heading: 0 })
  expect(shapeOf([seen({ name: 'Object' })]).kind).toBe('box') // nobody knows what it is
  expect(shapeOf([seen({ moves: 3 })]).heading).toBe(Math.PI) // comes towards the car
  expect(shapeOf([seen({ moves: 0.4 })]).heading).toBe(0)
  expect(shapeOf([seen({ moves: 3, heading: 0.2 })]).heading).toBe(0.2) // the sensor knows it better
  expect(shapeOf([seen({ name: 'Pedestrian', moves: 1.5 })]).heading).toBe(1.5)
})

it('lets lines begin, end and go over into the road softly', () => {
  const points = Array.from({ length: 51 }, (_, x) => ({ x, y: 0 }))
  const seen = fading(points)
  expect([0, 25, 50].map((x) => seen({ x, y: 0 }))).toEqual([0, 1, 0])
  expect(seen({ x: 40, y: 0 })).toBeGreaterThan(seen({ x: 45, y: 0 }))
  const geometry = softBand([...points.slice(0, 11), null, ...points.slice(20)], 0.2, 0.03, seen)
  const [place, color] = [geometry.getAttribute('position'), geometry.getAttribute('color')]
  expect([place.count, color.itemSize, color.count]).toEqual([(10 + 30) * 18, 4, (10 + 30) * 18])
  const at25 = Array.from({ length: place.count }, (_, i) => i).filter((i) => place.getX(i) === 25)
  for (const i of at25) expect(color.getW(i)).toBe(Math.abs(place.getY(i)) > 0.1 ? 0 : 1)
})

it('makes bands on the road, with gaps', () => {
  const geometry = band([{ x: 0, y: 0 }, { x: 10, y: 0 }, null, { x: 20, y: 0 }, { x: 20, y: 5 }], 0.4, 0.02)
  expect(geometry.getAttribute('position').count).toBe(4 * 6) // one part for each step, also in the gap
  const { min, max } = new Box3().setFromObject(new Mesh(geometry, new MeshBasicMaterial()))
  expect([min.y, max.y, min.z]).toEqual([expect.closeTo(-0.2, 1), 5.0, expect.anything()])
  expect(geometry.getAttribute('position').array.every(Number.isFinite)).toBe(true)
  expect([drivenAt([0, 10, 20], 5), drivenAt([0, 10, 20], 10), drivenAt([0, 10, 20], 99), drivenAt([0, 10], -1)]).toEqual([1, 2, 3, 0])
})

it('finds what is under the mouse, the closest one first', () => {
  const ray = (y: number, z: number) => new Ray(new Vector3(0, y, z), new Vector3(1, 0, 0))
  const objects = [seen({ slot: '1', x: 40 }), seen({ slot: '2', x: 20 }), seen({ slot: '3', x: 30, y: 5, up: 4 })]
  expect(hitsOf(ray(0, 1), objects).map((o) => o.slot)).toEqual(['2', '1'])
  expect(hitsOf(ray(5, 1), objects)).toEqual([]) // below a bridge
  expect(hitsOf(ray(5, 5), objects).map((o) => o.slot)).toEqual(['3'])
})
