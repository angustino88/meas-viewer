import type { RoadUser, SensorOptions, SurroundingsData, VehicleOptions } from '../../api/types'
import { NOTHING, type Roadside, roadsideAt } from './roadside'
import { type Fact, factsOfLine, factsOfObject, metres, reader } from './told'
import type { Side } from './vehicleInputs'
import { optionsOf, splitKey } from './vehicleMap'

export { metres } from './told'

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
  key: string // its ID, or its number there when it has none
  slot: string // its number there, which can be another one later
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
  from: Point | null // the point to which the sensor measures. null: the middle
  heading: number | null // relative to the own car
  moves: number | null // direction over ground, relative to the own car. null: stands, or nobody knows
  pace: number | null // m/s over ground. null: nobody knows
  ahead: number // as the sensor measured it. With a name of the sensor: from the own car, 0 is beside it
  side: number
  speed: string
  oncoming: boolean // it drives against the direction of the own car, wherever it is
  predicted: boolean // the sensor does not see it now
  selected: boolean // by a function of the car
  ttc: number | null // s
  facts: Fact[] // everything else
}
/** Where it is, and which point of the thing it is: half a length and half a width from its middle, in its own direction. closest: the side to the own car, whichever it is. */
interface Point { x: number; y: number; along: number; aside: number; turned: number; closest?: boolean }
/** guessed: nobody knows whether it is dashed, so it is drawn as a solid one. edge: how high the edge of the road is drawn, in metres. null: a line on the road */
export interface Line { sensor: string; side: Side; points: { x: number; y: number }[]; dashed: boolean; guessed: boolean; width: number; edge: number | null; facts: Fact[] }
export interface Scene extends Roadside {
  objects: Seen[]
  lines: Line[]
  groups: Seen[][] // what is probably the same thing, seen by several sensors
  mounted: { sensor: string; x: number; y: number; z: number; yaw: number }[]
}

/** How long it is in the direction of the own car. What stands sideways is as long as it is wide. */
const reach = (length: number, width: number, turned: number | null) => (turned ? Math.abs(Math.cos(turned)) * length + Math.abs(Math.sin(turned)) * width : length)
const reachOf = (o: Pick<Seen, 'length' | 'width' | 'heading' | 'round'>) => reach(o.length, o.width, o.round ? null : o.heading)

const middleOf = ({ x, y, along, aside, turned, closest }: Point, length: number, width: number): [number, number] => {
  if (closest) return [x - along * reach(length, width, turned), y]
  const [a, b] = [along * length, aside * width]
  return [x - a * Math.cos(turned) + b * Math.sin(turned), y - a * Math.sin(turned) - b * Math.cos(turned)]
}
/** The point of an object to which its distances are measured: "front left". null: not known. */
export function pointOf(name: string): { along: number; aside: number } | null {
  if (!name) return null
  const is = (x: string) => name.split(' ').includes(x)
  return { along: is('front') ? 0.5 : is('rear') ? -0.5 : 0, aside: is('left') ? 0.5 : is('right') ? -0.5 : 0 }
}
/** How high the edge of a road is drawn. Only its type is known, not its height. */
export const edgeHeight = (type: string) => ({ curb: 0.12, 'guard rail': 0.75 }[type] ?? 0.04)

const kmh = (v: number) => `${Math.round(Math.abs(v) * 3.6)} km/h`

/** What it does on the road. Radars send the speed relative to the own car, so the own speed is added. */
export function speedText(x: number | null, y: number | null, own: number | null, ground: boolean): string {
  if (x === null) return ''
  if (!ground && own === null) return `${x < 0 ? '−' : '+'}${kmh(x)} relative`
  const ahead = ground ? x : x + own!
  const total = Math.hypot(ahead, y ?? 0)
  if (total < 0.5) return y === null ? 'stands or crosses' : 'stands' // without the speed to the side, nobody knows
  return Math.abs(y ?? 0) > Math.abs(ahead) ? `${kmh(total)}, crossing` : kmh(total)
}
function isOncoming(x: number | null, y: number | null, own: number | null, ground: boolean): boolean {
  if (x === null || (!ground && own === null)) return false
  const ahead = ground ? x : x + own!
  return ahead < 0 && Math.abs(y ?? 0) <= -ahead && Math.hypot(ahead, y ?? 0) >= 0.5
}
/** Its speed and where it goes. An oncoming car no longer comes towards us when it has passed. */
export const paceText = (o: Pick<Seen, 'speed' | 'oncoming' | 'ahead'>) => (o.oncoming ? `${o.speed}, ${o.ahead > 0 ? 'coming towards you' : 'going the other way'}` : o.speed)

const moving = (x: number | null, y: number | null, own: number | null, ground: boolean) => {
  if (x === null || (!ground && own === null)) return { moves: null, pace: null }
  const ahead = ground ? x : x + own!
  const pace = Math.hypot(ahead, y ?? 0)
  if (pace < 0.8) return { moves: null, pace: y === null ? null : pace } // it can still go across the road
  return { moves: Math.atan2(y ?? 0, ahead), pace }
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
  if (!data.t_ns.length || t < data.t_ns[0]! - 1e8 || t > data.t_ns.at(-1)! + 1e8) return { objects: [], lines: [], groups: [], mounted: [], ...NOTHING }
  const at = reader(data, t)
  const objects = data.objects.flatMap((o: RoadUser): Seen[] => {
    const { sensor, rest } = splitKey(o.key)
    if (hidden.includes(sensor)) return []
    const how = optionsOf(options, sensor)
    const { turn, place } = mounted(how)
    const told = at(o)
    const [dx, dy] = [told.number('distance_x', 5), told.number('distance_y', 2)]
    if (dx === null || dy === null) return []
    const number = told.number('type') ?? 0
    const type = TYPES[number] ?? TYPES[0]!
    const sizes = SIZES.map((x) => [x, told.number(x) || null] as const)
    const [length, width, height] = sizes.map(([x, v]) => v ?? type[x]) as [number, number, number]
    const up = told.number('distance_z', 1)
    const middle = up === null ? null : up + how.z + AXLE
    const [px, py] = sensor ? place(dx, dy) : [dx, dy]
    let [vx, vy] = [told.number('speed_x', 5), told.number('speed_y', 5)]
    if (sensor && how.yaw) [vx, vy] = vx === null || vy === null ? [null, null] : turn(vx, vy) // one part alone cannot be turned
    const sent = told.number('heading', 0.5)
    const heading = sent === null ? null : sent + (sensor ? (how.yaw * Math.PI) / 180 : 0)
    const moves = moving(vx, vy, own, how.objects_ground)
    const point = pointOf(told.means('point'))
    // The sensor says to which point it measures, or it sees the closest side. The rest of a car behind us is still further behind.
    const from = point ? { x: px, y: py, ...point, turned: heading ?? (Math.abs(moves.moves ?? 0) > Math.PI / 2 ? Math.PI : 0) }
      : how.objects_center ? null : { x: px, y: py, along: px < 0 ? 0.5 : -0.5, aside: 0, turned: number === PEDESTRIAN ? 0 : heading ?? 0, closest: true }
    const [x, y] = from ? middleOf(from, length, width) : [px, py]
    const id = told.number('id')
    const round = number === PEDESTRIAN
    return [{
      sensor, key: String(id ?? rest), slot: rest, name: type.name, round, x, y, length, width, height,
      measured: Object.fromEntries(sizes.flatMap(([x, v]) => (v ? [[x, true]] : []))),
      middle, up: above(middle, height), from, ...moves, heading,
      ahead: sensor ? gap(x, reachOf({ length, width, heading, round })) : dx - options.objects_from, side: y, speed: speedText(vx, vy, own, how.objects_ground), oncoming: isOncoming(vx, vy, own, how.objects_ground),
      predicted: told.means('state') === 'predicted', selected: told.flag('selected') ?? false, ttc: told.number('ttc'), facts: factsOfObject(told),
    }]
  })
  const lines = Object.entries(data.lanes).flatMap(([lane, values]): Line[] => {
    const { sensor, rest } = splitKey(lane)
    if (hidden.includes(sensor)) return []
    const { place } = mounted(optionsOf(options, sensor))
    const told = at(values)
    const offset = told.number('offset', 1)
    if (offset === null) return []
    const [angle, curvature, change] = [told.number('angle', 0.1) ?? 0, told.number('curvature', 0.01) ?? 0, told.number('curvature_change', 0.01) ?? 0]
    const range = Math.min(told.number('range', 10) || LINE_LENGTH, 200)
    const [type, points, side] = [told.means('type'), [], rest as Side] as [string, Line['points'], Side]
    for (let x = Math.max(told.number('range_start') ?? 0, 0); x <= range; x += 1) {
      const y = offset + Math.tan(angle) * x + (curvature / 2) * x ** 2 + (change / 6) * x ** 3
      const [px, py] = sensor ? place(x, y) : [x + options.lanes_from, y]
      points.push({ x: px, y: py })
    }
    if (points.length < 2) return []
    const over = (range - Math.max(told.number('range_start') ?? 0, 0)) % 1
    if (over > 0.01) { // to the exact end, so that it does not jump by a metre
      const [a, b] = [points.at(-2)!, points.at(-1)!]
      points.push({ x: b.x + (b.x - a.x) * over, y: b.y + (b.y - a.y) * over })
    }
    const edge = side.startsWith('road_edge') ? edgeHeight(type) : null
    return [{ sensor, side, points, dashed: edge === null && type === 'dashed', guessed: edge === null && type !== 'dashed' && type !== 'solid', width: Math.min(told.number('marking_width') || 0.14, 0.6), edge, facts: factsOfLine(told) }]
  })
  objects.sort((a, b) => Math.hypot(a.x, a.y) - Math.hypot(b.x, b.y))
  const places = Object.entries(options.sensors).flatMap(([sensor, { x, y, z, yaw }]) => (hidden.includes(sensor) ? [] : [{ sensor, x, y, z, yaw: (yaw * Math.PI) / 180 }]))
  const groups = together(objects).map(sameSize)
  const roadside = roadsideAt(data, t, options, hidden, (sensor) => { const how = optionsOf(options, sensor); return { how, place: mounted(how).place } }, FRONT, AXLE)
  return { objects: groups.flat(), lines, groups, mounted: places, ...roadside }
}

const above = (middle: number | null, height: number) => (middle === null ? 0 : Math.max(middle - height / 2, 0))

/** A sensor that does not know what it sees, how long it is, or to which side it is turned, gets this from the others. Otherwise a pedestrian would have the length of a car. */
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
    const round = !typed && !!known?.round
    const heading = o.heading ?? group.find((other) => other.heading !== null)?.heading ?? null
    const from = o.from && o.heading === null && heading !== null && !round ? { ...o.from, turned: heading } : o.from
    const [x, y] = from ? middleOf(from, size.length, size.width) : [o.x, o.y]
    return { ...o, ...size, x, y, from, heading, side: y, round, up: above(o.middle, size.height), ahead: o.sensor ? gap(x, reachOf({ ...size, heading, round })) : o.ahead }
  })
}

/** How far two sensors are apart about the same thing, in metres. null: it is not the same. */
function apart(a: Seen, b: Seen): number | null {
  // One sensor can say how long a truck is and the other one not. So their closest sides count too.
  const side = (o: Seen) => o.x - (Math.sign(o.x) * reachOf(o)) / 2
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

export const aheadText = (m: number) => `${metres(Math.abs(m))} ${m < 0 ? 'behind' : 'ahead'}`
/** What is known about its height. */
export const heightText = (o: Seen) => [o.measured.height && `${o.height.toFixed(1)} m high`, o.up > 0.3 && `${o.up.toFixed(1)} m above the road`].filter(Boolean).join(', ')
export const placeText = (o: Seen) => [o.sensor && !o.ahead ? 'beside' : aheadText(o.ahead), sideText(o.side)].filter(Boolean).join(', ')
/** Written at an object that was clicked, so that one can watch it while P1 moves. */
export const liveText = (o: Seen) => [placeText(o), paceText(o), o.ttc !== null && `TTC ${o.ttc.toFixed(1)} s`].filter(Boolean).join(', ')
export const sideText = (m: number) => (Math.abs(m) < 0.05 ? '' : `${metres(Math.abs(m))} ${m > 0 ? 'left' : 'right'}`)
/** Its type and color. */
export const lineText = ({ facts, guessed }: Pick<Line, 'facts' | 'guessed'>) => {
  const [type, color] = ['Type', 'Color'].map((name) => facts.find(([x]) => x === name)?.[1].toLowerCase())
  const known = guessed && (!type || /unknown|unbekannt/.test(type)) ? 'type unknown' : guessed ? `type ${type} unknown` : type
  return [known, color].filter(Boolean).join(', ')
}

const [DASH, STEP] = [3, 9] // m, a usual line in a city. Where a dash begins is not measured
/** The painted parts of a line. `way` is how far the car has driven, so that they stay where they are on the road. */
export function dashes(points: Line['points'], way: number): Line['points'][] {
  const at = (i: number) => { const [a, b] = [points[Math.floor(i)]!, points[Math.ceil(i)]!]; const part = i % 1; return { x: a.x + (b.x - a.x) * part, y: a.y + (b.y - a.y) * part } }
  const found = []
  const end = points.length - 1 // one point for each metre
  for (let start = -((((way + points[0]!.x) % STEP) + STEP) % STEP); start < end; start += STEP) {
    const [from, to] = [Math.max(start, 0), Math.min(start + DASH, end)]
    if (to - from < 0.05) continue
    const inside = points.slice(Math.floor(from) + 1, Math.ceil(to))
    found.push([at(from), ...inside, at(to)])
  }
  return found
}
