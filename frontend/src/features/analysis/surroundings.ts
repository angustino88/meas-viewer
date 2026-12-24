import type { RoadUser, SensorOptions, SurroundingsData, VehicleOptions } from '../../api/types'
import { optionsOf, type Side, splitKey } from './vehicleMap'

/** Numbered as on the server. The size is used when the sensor does not send one. */
const TYPES = [
  { name: 'Object', length: 4, width: 1.8, height: 1.5 }, { name: 'Car', length: 4.5, width: 1.8, height: 1.5 }, { name: 'Truck', length: 10, width: 2.5, height: 3.4 },
  { name: 'Motorcycle', length: 2.2, width: 0.8, height: 1.6 }, { name: 'Bicycle', length: 1.8, width: 0.6, height: 1.8 }, { name: 'Pedestrian', length: 0.5, width: 0.5, height: 1.8 },
]
const SIZES = ['length', 'width', 'height'] as const
const PEDESTRIAN = 5
export const WALKER = 0.35 // m, half of a drawn pedestrian
export const [FRONT, REAR] = [3.65, -0.9] // m, the own car from its rear axle
export const AXLE = 0.32 // m, the middle of the rear axle above the road

/** One road user at one moment, in metres from the rear axle of the own car: x ahead, y to the left. */
export interface Seen {
  sensor: string // '' when the sensors have no names
  key: string // its number there
  name: string
  round: boolean
  x: number // its middle
  y: number
  length: number
  width: number
  height: number
  measured: Partial<Record<'length' | 'width' | 'height', true>> // the others are usual ones for the type
  up: number // its lowest point above the road. 0, if the sensor does not say it
  middle: number | null // its middle above the road, as the sensor says it
  near: number | null // x of its closest side, when the sensor measures to this side
  heading: number | null // relative to the own car
  moves: number | null // direction over ground, relative to the own car. null: stands, or nobody knows
  pace: number | null // m/s over ground
  ahead: number // as the sensor measured it. With a name of the sensor: from the own car, 0 is beside it
  side: number
  speed: string
}
export interface Line { sensor: string; side: Side; points: { x: number; y: number }[] }
export interface Scene {
  objects: Seen[]
  lines: Line[]
  groups: Seen[][] // what is probably the same thing, seen by several sensors
  mounted: { sensor: string; x: number; y: number; z: number; yaw: number }[]
}

const last = (t_ns: number[], t: number) => {
  let low = 0
  let high = t_ns.length - 1
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (t_ns[middle]! <= t) low = middle
    else high = middle - 1
  }
  return low
}

type Values = Partial<Record<string, (number | null)[] | string>>
/** Between two moments it moves on evenly, unless it is suddenly somewhere else. */
function reader(data: SurroundingsData, t: number) {
  const i = last(data.t_ns, t)
  const step = data.t_ns[i + 1] === undefined ? 0 : (t - data.t_ns[i]!) / (data.t_ns[i + 1]! - data.t_ns[i]!)
  const part = Math.min(Math.max(step, 0), 1)
  return (values: Values, name: string, jump = 0): number | null => {
    const v = values[name]
    if (!v || typeof v === 'string') return null
    const [a, b] = [v[i] ?? null, v[i + 1] ?? null]
    return a === null || b === null || Math.abs(b - a) > jump ? a : a + (b - a) * part
  }
}

const kmh = (v: number) => `${Math.round(Math.abs(v) * 3.6)} km/h`

/** What it does on the road. Radars send the speed relative to the own car, so the own speed is added. */
export function speedText(x: number | null, y: number | null, own: number | null, ground: boolean): string {
  if (x === null) return ''
  if (!ground && own === null) return `${x < 0 ? '−' : '+'}${kmh(x)} relative`
  const ahead = ground ? x : x + own!
  const total = Math.hypot(ahead, y ?? 0)
  if (total < 0.5) return y === null ? 'stands or crosses' : 'stands' // without the speed to the side, nobody knows
  if (Math.abs(y ?? 0) > Math.abs(ahead)) return `${kmh(total)}, crossing`
  return ahead < 0 ? `${kmh(total)}, coming towards you` : kmh(total)
}

const moving = (x: number | null, y: number | null, own: number | null, ground: boolean) => {
  if (x === null || (!ground && own === null)) return { moves: null, pace: null }
  const ahead = ground ? x : x + own!
  const pace = Math.hypot(ahead, y ?? 0)
  return { moves: pace < 0.8 ? null : Math.atan2(y ?? 0, ahead), pace }
}

/** From where the sensor is to the rear axle of the car. */
function mounted({ x, y, yaw }: SensorOptions) {
  const [cos, sin] = [Math.cos((yaw * Math.PI) / 180), Math.sin((yaw * Math.PI) / 180)]
  const turn = (a: number, b: number): [number, number] => (yaw ? [a * cos - b * sin, a * sin + b * cos] : [a, b])
  return { turn, place: (a: number, b: number): [number, number] => { const [c, d] = turn(a, b); return [x + c, y + d] } }
}

/** How far it is ahead of the own car, less than 0 behind it, and 0 beside it. */
function gap(x: number, length: number): number {
  const near = x > 0 ? x - length / 2 : x + length / 2
  return x > 0 ? Math.max(near - FRONT, 0) : Math.min(near - REAR, 0)
}

/** Everything around the car at this time. `own` is the speed of the car in m/s, `hidden` are sensors. */
export function sceneAt(data: SurroundingsData, t: number, options: VehicleOptions, own: number | null, hidden: readonly string[] = []): Scene {
  if (!data.t_ns.length || t < data.t_ns[0]! - 1e8 || t > data.t_ns.at(-1)! + 1e8) return { objects: [], lines: [], groups: [], mounted: [] }
  const at = reader(data, t)
  const objects = data.objects.flatMap((o: RoadUser): Seen[] => {
    const { sensor, rest: key } = splitKey(o.key)
    if (hidden.includes(sensor)) return []
    const how = optionsOf(options, sensor)
    const { turn, place } = mounted(how)
    const values = o as unknown as Values
    const [dx, dy] = [at(values, 'distance_x', 5), at(values, 'distance_y', 2)]
    if (dx === null || dy === null) return []
    const number = at(values, 'type') ?? 0
    const type = TYPES[number] ?? TYPES[0]!
    const sizes = SIZES.map((x) => [x, at(values, x) || null] as const)
    const [length, width, height] = sizes.map(([x, v]) => v ?? type[x]) as [number, number, number]
    const up = at(values, 'distance_z', 1)
    const middle = up === null ? null : up + how.z + AXLE
    const [px, y] = sensor ? place(dx, dy) : [dx, dy]
    // The sensor sees the closest side. The rest of a car behind us is still further behind.
    const x = how.objects_center ? px : px + (px < 0 ? -length : length) / 2
    let [vx, vy] = [at(values, 'speed_x', 5), at(values, 'speed_y', 5)]
    if (sensor && how.yaw) [vx, vy] = vx === null || vy === null ? [null, null] : turn(vx, vy) // one part alone cannot be turned
    const heading = at(values, 'heading', 0.5)
    return [{
      sensor, key, name: type.name, round: number === PEDESTRIAN, x, y, length, width, height,
      measured: Object.fromEntries(sizes.flatMap(([x, v]) => (v ? [[x, true]] : []))),
      middle, up: above(middle, height), near: how.objects_center ? null : px, ...moving(vx, vy, own, how.objects_ground),
      heading: heading === null ? null : heading + (sensor ? (how.yaw * Math.PI) / 180 : 0),
      ahead: sensor ? gap(x, length) : dx - options.objects_from, side: y, speed: speedText(vx, vy, own, how.objects_ground),
    }]
  })
  const lines = Object.entries(data.lanes).flatMap(([lane, values]): Line[] => {
    const { sensor, rest: side } = splitKey(lane)
    if (hidden.includes(sensor)) return []
    const { place } = mounted(optionsOf(options, sensor))
    const offset = at(values, 'offset', 1)
    if (offset === null) return []
    const [angle, curvature, change] = [at(values, 'angle', 0.1) ?? 0, at(values, 'curvature', 0.01) ?? 0, at(values, 'curvature_change', 0.01) ?? 0]
    const range = Math.min(at(values, 'range') || LINE_LENGTH, 200)
    const points = []
    for (let x = 0; x <= range; x += 1) {
      const y = offset + Math.tan(angle) * x + (curvature / 2) * x ** 2 + (change / 6) * x ** 3
      const [px, py] = sensor ? place(x, y) : [x + options.lanes_from, y]
      points.push({ x: px, y: py })
    }
    return [{ sensor, side: side as Side, points }]
  })
  objects.sort((a, b) => Math.hypot(a.x, a.y) - Math.hypot(b.x, b.y))
  const places = Object.entries(options.sensors).flatMap(([sensor, { x, y, z, yaw }]) => (hidden.includes(sensor) ? [] : [{ sensor, x, y, z, yaw: (yaw * Math.PI) / 180 }]))
  const groups = together(objects).map(sameSize)
  return { objects: groups.flat(), lines, groups, mounted: places }
}

const above = (middle: number | null, height: number) => (middle === null ? 0 : Math.max(middle - height / 2, 0))

/** A sensor that does not know what it sees, or how long it is, gets this from the others. Otherwise a pedestrian would have the length of a car. */
export function sameSize(group: Seen[]): Seen[] {
  const known = group.find((o) => o.name !== TYPES[0]!.name)
  return group.map((o) => {
    const typed = o.name !== TYPES[0]!.name
    if (o.round || group.length < 2) return o // pedestrians are all about the same
    const size = { length: o.length, width: o.width, height: o.height }
    for (const x of SIZES) {
      const from = o.measured[x] ? null : group.find((other) => other.measured[x]) ?? (typed ? null : known)
      if (from) size[x] = from[x]
    }
    const x = o.near === null ? o.x : o.near + ((o.near < 0 ? -1 : 1) * size.length) / 2
    return { ...o, ...size, x, round: !typed && !!known?.round, up: above(o.middle, size.height), ahead: o.sensor ? gap(x, size.length) : o.ahead }
  })
}

/** How far two sensors are apart about the same thing, in metres. null: it is not the same. */
function apart(a: Seen, b: Seen): number | null {
  // One sensor can say how long a truck is and the other one not. So their closest sides count too.
  const side = (o: Seen) => o.x - (Math.sign(o.x) * o.length) / 2
  const dx = Math.min(Math.abs(a.x - b.x), Math.abs(side(a) - side(b)))
  const dy = Math.abs(a.y - b.y)
  const far = Math.hypot(a.x, a.y)
  // Never as far as the next lane.
  return dx > Math.max(3, 0.08 * far) || dy > Math.min(Math.max(1.2, 0.03 * far), 1.75) ? null : Math.hypot(dx, dy)
}

/** Puts together what several sensors see at the same place, the closest pairs first. */
export function together(objects: Seen[]): Seen[][] {
  const groups = new Map(objects.map((o) => [o, [o]]))
  const pairs = objects.flatMap((a, i) => objects.slice(i + 1).flatMap((b) => {
    const distance = a.sensor === b.sensor ? null : apart(a, b)
    return distance === null ? [] : [{ a, b, distance }]
  }))
  for (const { a, b } of pairs.sort((x, y) => x.distance - y.distance)) {
    const [one, two] = [groups.get(a)!, groups.get(b)!]
    if (one === two || one.some((x) => two.some((y) => x.sensor === y.sensor))) continue // a sensor sees a thing once
    one.push(...two)
    for (const x of two) groups.set(x, one)
  }
  return [...new Set(groups.values())]
}

/** What the sensors say differently about one thing, in metres. */
export const spread = (group: Seen[]) => Math.max(0, ...group.flatMap((a, i) => group.slice(i + 1).map((b) => Math.hypot(a.ahead - b.ahead, a.side - b.side))))
/** Its name, from the first sensor that knows it. */
export const nameOf = (group: Seen[]) => (group.find((o) => o.name !== TYPES[0]!.name) ?? group[0]!).name
const LINE_LENGTH = 50 // m, when the camera does not say how far it sees

export const metres = (m: number) => `${Math.abs(m) < 9.95 ? m.toFixed(1) : Math.round(m)} m`
export const aheadText = (m: number) => `${metres(Math.abs(m))} ${m < 0 ? 'behind' : 'ahead'}`
/** What is known about its height. */
export const heightText = (o: Seen) => [o.measured.height && `${o.height.toFixed(1)} m high`, o.up > 0.3 && `${o.up.toFixed(1)} m above the road`].filter(Boolean).join(', ')
export const placeText = (o: Seen) => [o.sensor && !o.ahead ? 'beside' : aheadText(o.ahead), sideText(o.side)].filter(Boolean).join(', ')
export const sideText = (m: number) => (Math.abs(m) < 0.05 ? '' : `${metres(Math.abs(m))} ${m > 0 ? 'left' : 'right'}`)
