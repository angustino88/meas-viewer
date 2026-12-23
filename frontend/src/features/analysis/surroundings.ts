import type { RoadUser, SurroundingsData, VehicleOptions } from '../../api/types'
import type { Side } from './vehicleMap'

/** Numbered as on the server. The size is used when the sensor does not send one. */
const TYPES = [
  { name: 'Object', length: 4, width: 1.8 }, { name: 'Car', length: 4.5, width: 1.8 }, { name: 'Truck', length: 10, width: 2.5 },
  { name: 'Motorcycle', length: 2.2, width: 0.8 }, { name: 'Bicycle', length: 1.8, width: 0.6 }, { name: 'Pedestrian', length: 0.5, width: 0.5 },
]
const PEDESTRIAN = 5
export const WALKER = 0.35 // m, half of a drawn pedestrian

/** One road user at one moment, in metres from the rear axle of the own car: x ahead, y to the left. */
export interface Seen {
  key: string
  name: string
  round: boolean
  x: number // its middle
  y: number
  length: number
  width: number
  heading: number | null // relative to the own car
  ahead: number // as the sensor measured it
  side: number
  speed: string
}
export interface Line { side: Side; points: { x: number; y: number }[] }
export interface Scene { objects: Seen[]; lines: Line[] }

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

/** Everything around the car at this time. `own` is the speed of the car in m/s. */
export function sceneAt(data: SurroundingsData, t: number, options: VehicleOptions, own: number | null): Scene {
  if (!data.t_ns.length || t < data.t_ns[0]! - 1e8 || t > data.t_ns.at(-1)! + 1e8) return { objects: [], lines: [] }
  const at = reader(data, t)
  const objects = data.objects.flatMap((o: RoadUser): Seen[] => {
    const values = o as unknown as Values
    const [dx, dy] = [at(values, 'distance_x', 5), at(values, 'distance_y', 2)]
    if (dx === null || dy === null) return []
    const number = at(values, 'type') ?? 0
    const type = TYPES[number] ?? TYPES[0]!
    const [length, width] = [at(values, 'length') || type.length, at(values, 'width') || type.width]
    // The sensor sees the closest side. The rest of a car behind us is still further behind.
    const x = options.objects_center ? dx : dx + (dx < 0 ? -length : length) / 2
    return [{
      key: o.key, name: type.name, round: number === PEDESTRIAN, x, y: dy, length, width, heading: at(values, 'heading', 0.5),
      ahead: dx - options.objects_from, side: dy, speed: speedText(at(values, 'speed_x', 5), at(values, 'speed_y', 5), own, options.objects_ground),
    }]
  })
  const lines = Object.entries(data.lanes).flatMap(([side, values]): Line[] => {
    const offset = at(values, 'offset', 1)
    if (offset === null) return []
    const [angle, curvature, change] = [at(values, 'angle', 0.1) ?? 0, at(values, 'curvature', 0.01) ?? 0, at(values, 'curvature_change', 0.01) ?? 0]
    const range = Math.min(at(values, 'range') || LINE_LENGTH, 200)
    const points = []
    for (let x = 0; x <= range; x += 1) points.push({ x: x + options.lanes_from, y: offset + Math.tan(angle) * x + (curvature / 2) * x ** 2 + (change / 6) * x ** 3 })
    return [{ side: side as Side, points }]
  })
  return { objects: objects.sort((a, b) => Math.hypot(a.x, a.y) - Math.hypot(b.x, b.y)), lines }
}
const LINE_LENGTH = 50 // m, when the camera does not say how far it sees

export const metres = (m: number) => `${Math.abs(m) < 9.95 ? m.toFixed(1) : Math.round(m)} m`
export const aheadText = (m: number) => `${metres(Math.abs(m))} ${m < 0 ? 'behind' : 'ahead'}`
export const sideText = (m: number) => (Math.abs(m) < 0.05 ? '' : `${metres(Math.abs(m))} ${m > 0 ? 'left' : 'right'}`)
