import { create } from 'zustand'
import type { Adjust, By, CarLamp, Door, Group, SignalInfo, VehicleData, VehicleMethod, VehicleOptions, VehicleRole, VehicleSetup, Wheel } from '../../api/types'
import { formatValue } from '../../shared/format'
import { signalsOf } from '../workspace/compare'
import type { Chosen } from './carParts'

export const ROLES: { role: VehicleRole; label: string }[] = [
  { role: 'speed', label: 'Speed' },
  { role: 'wheel_speed_fl', label: 'Wheel front left' }, { role: 'wheel_speed_fr', label: 'Wheel front right' },
  { role: 'wheel_speed_rl', label: 'Wheel rear left' }, { role: 'wheel_speed_rr', label: 'Wheel rear right' },
  { role: 'yaw_rate', label: 'Yaw rate' },
  { role: 'acceleration_x', label: 'Acceleration ahead' }, { role: 'acceleration_y', label: 'Acceleration to the side' },
  { role: 'steering', label: 'Steering wheel' }, { role: 'steering_speed', label: 'Speed of the steering wheel' }, { role: 'brake', label: 'Brake' },
  { role: 'brake_pressure', label: 'Brake pressure' }, { role: 'pedal_pressure', label: 'Brake pressure from the pedal' },
  { role: 'gear', label: 'Gear' }, { role: 'latitude', label: 'GPS latitude' }, { role: 'longitude', label: 'GPS longitude' },
  { role: 'turn_signal', label: 'Turn signal' }, { role: 'turn_left', label: 'Left turn lamp' }, { role: 'turn_right', label: 'Right turn lamp' }, { role: 'hazard', label: 'Hazard lights' },
  { role: 'low_beam', label: 'Low beam' }, { role: 'high_beam', label: 'High beam' }, { role: 'fog_front', label: 'Front fog light' }, { role: 'fog_rear', label: 'Rear fog light' }, { role: 'brake_light', label: 'Brake light' },
  { role: 'engine_speed', label: 'Engine speed' }, { role: 'power', label: 'Power of the electric motor' }, { role: 'fuel_level', label: 'Fuel' }, { role: 'battery_level', label: 'Battery of the electric car' },
  { role: 'range', label: 'Range' }, { role: 'odometer', label: 'Mileage' }, { role: 'outside_temperature', label: 'Outside temperature' }, { role: 'coolant_temperature', label: 'Coolant temperature' }, { role: 'battery_temperature', label: 'Battery temperature' },
  { role: 'ready', label: 'Ready to drive' }, { role: 'check_engine', label: 'Engine warning' }, { role: 'oil_pressure', label: 'Oil pressure warning' }, { role: 'coolant_hot', label: 'Coolant warning' }, { role: 'charging', label: '12 V battery warning' },
  { role: 'brake_system', label: 'Brake warning' }, { role: 'parking_brake', label: 'Parking brake' }, { role: 'abs', label: 'ABS warning' }, { role: 'esc', label: 'ESC warning' }, { role: 'airbag', label: 'Airbag warning' }, { role: 'seat_belt', label: 'Seat belt not fastened' },
  { role: 'tyre_pressure', label: 'Tyre pressure warning' }, { role: 'fuel_low', label: 'Low fuel warning' }, { role: 'door_open', label: 'Any door open' }, { role: 'door_fl', label: 'Front left door open' }, { role: 'door_fr', label: 'Front right door open' },
  { role: 'door_rl', label: 'Rear left door open' }, { role: 'door_rr', label: 'Rear right door open' }, { role: 'trunk', label: 'Trunk open' }, { role: 'hood', label: 'Hood open' }, { role: 'power_limited', label: 'Power limited' }, { role: 'ev_system', label: 'Electric system warning' },
]
/** The list of values next to the picture. Each group begins with this role. */
const FIRST: [VehicleRole, string][] = [['speed', 'Movement'], ['wheel_speed_fl', 'Wheels'], ['yaw_rate', 'Movement'], ['steering', 'Steering and brakes'], ['gear', 'Movement'], ['latitude', 'Position'], ['turn_signal', 'Lights'], ['engine_speed', 'Drive and energy'], ['ready', 'Warnings and doors']]
export const ROLE_GROUPS = ['Movement', 'Wheels', 'Steering and brakes', 'Lights', 'Drive and energy', 'Warnings and doors', 'Position'].map((title) => {
  let group = ''
  return { title, roles: ROLES.filter(({ role }) => { group = FIRST.find(([first]) => first === role)?.[1] ?? group; return group === title }) }
})
/** Only for the dashboard. The path and the picture do not need them. */
export const DASHBOARD_ROLES: ReadonlySet<VehicleRole> = new Set(ROLES.slice(ROLES.findIndex((x) => x.role === 'engine_speed')).map((x) => x.role))
/** The lamps of the car, and which of them each signal switches in the picture. */
export const LAMP_OF: Partial<Record<VehicleRole, CarLamp | null>> = {
  turn_signal: null, turn_left: 'left', turn_right: 'right', hazard: null, low_beam: 'low_beam', high_beam: 'high_beam', fog_front: 'fog_front', fog_rear: 'fog_rear', brake_light: 'brake_light',
}
export const METHODS: Record<VehicleMethod, string> = { all: 'GPS and car together', gps: 'GPS', yaw_rate: 'Speed and yaw rate', wheels: 'Wheels only', lateral: 'Speed and lateral acceleration', steering: 'Speed and steering', straight: 'Speed only' }

export type Signals = Record<string, string>
export interface Draft { signals: Signals; adjust: Record<string, Adjust>; options: VehicleOptions }
/** The middle of the picture in metres, pixels per metre, and the direction that points to the right. */
export interface Camera { x: number; y: number; scale: number; angle?: number }
/** The whole path, or the car in the middle, the car from close by with the road ahead to the right, from behind it, or its parts. */
export type View = 'path' | 'follow' | 'around' | '3d' | 'parts'
/** Where one looks from and to in 3D, in metres from the own car: ahead, to the left, up. */
export interface Camera3D { from: [number, number, number]; to: [number, number, number] }

/** Which signal was suggested for an input, by whom, and how many people have confirmed it. */
export type Offered = Record<string, { id: string; by: By; people?: number }>

interface VehicleState {
  draft: Draft | null // changed, but not kept yet
  offered: Offered | null // what was suggested for it. null: only what the server has suggested at first
  problems: string[] // of the mapping file that was loaded
  editing: boolean
  path: VehicleMethod | null // null: as in the options
  whole: boolean // the path of the whole recording, not only of the visible time
  view: View | null // null: around the car, if anything is known there
  camera: Camera | null // null: everything fits
  camera3d: Camera3D | null // null: from behind the car
  hidden: string[] // sensors that are not drawn
  pointed: string[] // objects under the mouse, in the picture or in the list, see seenId
  picked: string[] // objects that were clicked in the picture. Their rows in the list are open
  closed: string[] // messages that somebody has closed. Another one is shown again
  part: Chosen | null // in the view of the parts
  apart: number // how far the car is taken apart there, 0 to 1
  through: boolean // the parts that are not chosen are pale there
  dashboard: boolean
  large: boolean // the dashboard: with its road and its large dials
}
const initial: VehicleState = { draft: null, offered: null, problems: [], editing: false, path: null, whole: false, view: null, camera: null, camera3d: null, hidden: [], pointed: [], picked: [], closed: [], part: null, apart: 0.35, through: true, dashboard: true, large: false }

const DASHBOARD = 'vehicle-dashboard'
const LARGE = 'vehicle-dashboard-large'
const savedLarge = () => { try { return localStorage.getItem(LARGE) === 'on' } catch { return false /* storage not available */ } }
const savedDashboard = () => { try { return localStorage.getItem(DASHBOARD) !== 'off' } catch { return true /* storage not available */ } }
/** Kept while other panels are open. */
export const useVehicle = create<VehicleState>()(() => ({ ...initial, dashboard: savedDashboard(), large: savedLarge() }))
/** This browser remembers it. */
export function showDashboard(dashboard: boolean) {
  useVehicle.setState({ dashboard })
  try { localStorage.setItem(DASHBOARD, dashboard ? 'on' : 'off') } catch { /* storage not available */ }
}
export function enlargeDashboard(large: boolean) {
  useVehicle.setState({ large })
  try { localStorage.setItem(LARGE, large ? 'on' : 'off') } catch { /* storage not available */ }
}
/** For another recording. Who wants the dashboard wants it there too. */
export const resetVehicle = () => useVehicle.setState(({ dashboard, large }) => ({ ...initial, dashboard, large }))

/** Who has suggested these signals: the workspace, if it knows them, or their names. */
export const offeredBy = (signals: Signals, learned: Record<string, number> = {}): Offered =>
  Object.fromEntries(Object.entries(signals).map(([key, id]) => [key, learned[key] ? { id, by: 'memory' as const, people: learned[key] } : { id, by: 'name' as const }]))
export const firstOffered = (setup: VehicleSetup): Offered => (setup.known ? {} : offeredBy(setup.signals, setup.learned))

/** What the server needs to learn from it: what was suggested, by its name. */
export function offeredNames(offered: Offered, groups: Group[]) {
  const names = namesOf({ signals: Object.fromEntries(Object.entries(offered).map(([key, x]) => [key, x.id])), adjust: {} }, groups)
  return Object.fromEntries(Object.entries(names).map(([key, x]) => [key, { ...x, by: offered[key]!.by }]))
}

/** The inputs that are still as the workspace knows them. Those of all objects are one. */
export function knownInputs(offered: Offered, signals: Signals): { input: string; people: number }[] {
  const found = new Map<string, number>()
  for (const [key, x] of Object.entries(offered)) if (x.by === 'memory' && signals[key] === x.id) found.set(key.replace(/\.\d+\./, '.{n}.'), x.people ?? 1)
  return [...found].map(([input, people]) => ({ input, people }))
}

/** The signals that exist. After another DBC file was attached, some can be gone. */
export function chosenSignals(signals: Signals, groups: Group[]): Map<VehicleRole, SignalInfo> {
  const byId = signalsOf(groups)
  return new Map(ROLES.flatMap(({ role }) => {
    const found = byId.get(signals[role] ?? '')
    return found ? [[role, found.signal] as const] : []
  }))
}

/** As the server remembers them for other recordings: by their names. */
export function namesOf({ signals, adjust }: Pick<Draft, 'signals' | 'adjust'>, groups: Group[]) {
  const byId = signalsOf(groups)
  return Object.fromEntries(Object.entries(signals).flatMap(([key, id]) => {
    const found = byId.get(id)
    return found ? [[key, { name: found.signal.name, group: found.group.name, source: found.group.source, ...(adjust[key] && { adjust: adjust[key] }) }]] : []
  }))
}

/** What the server needs for the own car, or for everything around it. */
export function partOf({ signals, adjust }: Pick<Draft, 'signals' | 'adjust'>, groups: Group[], around: boolean): Pick<Draft, 'signals' | 'adjust'> {
  const byId = signalsOf(groups)
  const keys = Object.keys(signals).filter((key) => key.includes('.') === around && byId.has(signals[key]!))
  return { signals: Object.fromEntries(keys.map((key) => [key, signals[key]!])), adjust: Object.fromEntries(keys.flatMap((key) => (adjust[key] ? [[key, adjust[key]]] : []))) }
}

const LONGEST_NAME = 44
/** A message in parts, so that the names of signals in it stand out. Of a very long name only the end is shown: names from
 *  software begin with the same words, and differ there. */
export function messageParts(text: string, names: Iterable<string>): { text: string; name?: string }[] {
  const parts: { text: string; name?: string }[] = []
  const known = [...new Set(names)].filter(Boolean).sort((a, b) => b.length - a.length)
  for (let rest = text; rest;) {
    let [at, name] = [rest.length, '']
    for (const x of known) {
      const i = rest.indexOf(x)
      if (i >= 0 && i < at) [at, name] = [i, x]
    }
    if (at) parts.push({ text: rest.slice(0, at) })
    if (name) parts.push({ text: name.length > LONGEST_NAME ? `…${name.slice(1 - LONGEST_NAME)}` : name, name })
    rest = rest.slice(at + name.length)
  }
  return parts
}

/** Everything as the file says it. */
export const NO_ADJUST: Adjust = { factor: 1, offset: 0, unit: '', values: {} }
export const isAdjusted = (a: Adjust) => a.factor !== 1 || a.offset !== 0 || !!a.unit || Object.keys(a.values).length > 0

/** The changes of a mapping in short, such as "× 2, in m". */
export function adjustText(a: Adjust | undefined): string {
  if (!a) return ''
  return [a.factor !== 1 && `× ${a.factor}`, a.offset !== 0 && `${a.offset < 0 ? '−' : '+'} ${Math.abs(a.offset)}`, a.unit && `in ${a.unit}`, ...Object.entries(a.values).map(([n, x]) => `${n} = ${x}`)].filter(Boolean).join(', ')
}

/** Two wheels of an axle are enough for the speed. */
export const hasWheels = (signals: ReadonlyMap<VehicleRole, unknown>) => (['f', 'r'] as const).some((a) => signals.has(`wheel_speed_${a}l`) && signals.has(`wheel_speed_${a}r`))
export const canMove = (signals: ReadonlyMap<VehicleRole, unknown>) => signals.has('speed') || hasWheels(signals) || (signals.has('latitude') && signals.has('longitude'))

export interface Pose { x: number; y: number; heading: number; wheel: number; braking: boolean; backwards: boolean; slips: Wheel[]; lamps: CarLamp[]; open: Door[]; index: number; way: number; speed: number | null } // way: how far it has driven, in metres. speed: in m/s, less than 0 backwards
export const DOORS: Door[] = ['door_fl', 'door_fr', 'door_rl', 'door_rr', 'trunk', 'hood']
const NEAR = 1e9 // ns. Signals start a little later than the recording and end a little earlier

const WAYS = new WeakMap<VehicleData, number[]>()
/** How far the car has driven until each sample. */
function wayOf(data: VehicleData): number[] {
  let way = WAYS.get(data)
  if (!way) {
    way = []
    let sum = 0
    data.x.forEach((x, i) => {
      const [x0, y0, y] = [data.x[i - 1], data.y[i - 1], data.y[i]]
      if (x != null && y != null && x0 != null && y0 != null) sum += (data.backwards?.[i] ? -1 : 1) * Math.hypot(x - x0, y - y0)
      way!.push(sum)
    })
    WAYS.set(data, way)
  }
  return way
}

/** Where the car is at this time. Between two points it moves on evenly. */
export function poseAt(data: VehicleData, t: number): Pose | null {
  const { t_ns, x, y, heading } = data
  if (!t_ns.length || t < t_ns[0]! - NEAR || t > t_ns.at(-1)! + NEAR) return null
  let low = 0
  let high = t_ns.length - 1
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (t_ns[middle]! <= t) low = middle
    else high = middle - 1
  }
  const next = Math.min(low + 1, t_ns.length - 1)
  const [x0, y0, x1, y1] = [x[low], y[low], x[next], y[next]]
  if (x0 == null || y0 == null) return null
  const known = x1 != null && y1 != null
  const part = known && next > low ? Math.min(Math.max((t - t_ns[low]!) / (t_ns[next]! - t_ns[low]!), 0), 1) : 0
  const between = (a: number, b: number) => a + (b - a) * part
  return {
    x: known ? between(x0, x1) : x0, y: known ? between(y0, y1) : y0, heading: between(heading[low]!, heading[next]!),
    wheel: data.wheel?.[low] ?? 0, braking: (data.lamps.brake_light ?? data.braking)?.[low] ?? false, // some functions brake without the pedal
    backwards: data.backwards?.[low] ?? false,
    slips: (Object.keys(data.slips) as Wheel[]).filter((w) => data.slips[w]![low]), lamps: (Object.keys(data.lamps) as CarLamp[]).filter((x) => data.lamps[x]![low]), open: DOORS.filter((x) => data.telltales[x]?.[low]), index: low, way: between(wayOf(data)[low]!, wayOf(data)[next]!), speed: data.speed?.[low] ?? null,
  }
}

/** For the label at the own car. null: not known. */
export const ownSpeed = ({ speed, backwards }: Pick<Pose, 'speed' | 'backwards'>) => (speed === null ? null : `${Math.round(Math.abs(speed) * 3.6)} km/h${backwards && Math.abs(speed) * 3.6 >= 0.5 ? ' backwards' : ''}`)

const EDGE = 40 // px around the path
const CLOSEST = 60 // px per metre

export function fitCamera(data: Pick<VehicleData, 'x' | 'y'>, width: number, height: number): Camera {
  let [left, right, low, high] = [Infinity, -Infinity, Infinity, -Infinity]
  data.x.forEach((x, i) => {
    const y = data.y[i]
    if (x === null || y == null) return
    left = Math.min(left, x); right = Math.max(right, x); low = Math.min(low, y); high = Math.max(high, y)
  })
  if (left > right) return { x: 0, y: 0, scale: 10 }
  // A standing car still has some ground around it.
  const scale = Math.min(Math.max(width - 2 * EDGE, 20) / Math.max(right - left, 15), Math.max(height - 2 * EDGE, 20) / Math.max(high - low, 15))
  return { x: (left + right) / 2, y: (low + high) / 2, scale }
}

export interface Size { width: number; height: number }
export function toScreen(c: Camera, size: Size, x: number, y: number) {
  const [dx, dy, cos, sin] = [x - c.x, y - c.y, Math.cos(c.angle ?? 0), Math.sin(c.angle ?? 0)]
  return { left: size.width / 2 + (dx * cos + dy * sin) * c.scale, top: size.height / 2 - (dy * cos - dx * sin) * c.scale }
}
/** From pixels to the right and down to metres. */
export function toGround(c: Camera, right: number, down: number) {
  const [cos, sin] = [Math.cos(c.angle ?? 0), Math.sin(c.angle ?? 0)]
  return { x: (right * cos + down * sin) / c.scale, y: (right * sin - down * cos) / c.scale }
}

const AHEAD = 0.28 // of the width: the car is that far left of the middle, because the road ahead matters more
const ROAD = 75 // m that fit into the picture
/** The road ahead is to the right, and the left side is up. */
export function cameraAround(pose: Pose, size: Size, scale = Math.min(Math.max(size.width / ROAD, 5), 16)): Camera {
  const ahead = (size.width * AHEAD) / scale
  return { x: pose.x + ahead * Math.cos(pose.heading), y: pose.y + ahead * Math.sin(pose.heading), scale, angle: pose.heading }
}

/** The place under the pointer stays there. */
export function zoomAt(c: Camera, size: Size, left: number, top: number, factor: number): Camera {
  const scale = Math.min(Math.max(c.scale * factor, 0.0005), CLOSEST)
  const [right, down] = [left - size.width / 2, top - size.height / 2]
  const [before, after] = [toGround(c, right, down), toGround({ ...c, scale }, right, down)]
  return { ...c, x: c.x + before.x - after.x, y: c.y + before.y - after.y, scale }
}

/** A round length in metres for the scale and the grid, at most this many pixels. */
export function roundLength(scale: number, most = 120): number {
  const longest = most / scale
  const power = 10 ** Math.floor(Math.log10(longest))
  return ([5, 2].find((n) => n * power <= longest) ?? 1) * power
}
export const lengthText = (m: number) => (m >= 1000 ? `${m / 1000} km` : m >= 1 ? `${m} m` : `${Math.round(m * 100)} cm`)

/** The point of the path under the pointer. */
export function pointAt(data: VehicleData, camera: Camera, size: Size, left: number, top: number, reach = 18): number | null {
  let best = reach ** 2
  let found: number | null = null
  data.x.forEach((x, i) => {
    const y = data.y[i]
    if (x === null || y == null) return
    const p = toScreen(camera, size, x, y)
    const d = (p.left - left) ** 2 + (p.top - top) ** 2
    if (d < best) { best = d; found = i }
  })
  return found
}

/** What the driver would read: a text for states, otherwise the number with its unit. */
export function readout(value: number | string | null | undefined, table: Record<string, string> | null | undefined, unit: string, digits?: number): string {
  if (value === null || value === undefined) return '–'
  return table?.[String(value)] ?? `${formatValue(value, digits)}${unit && ` ${unit}`}`
}

/** How the path came about, and how far it can be trusted. */
export function trustOf(data: VehicleData): string {
  const helped = data.helped && data.helped >= 0.1 ? ` For ${data.helped < 10 ? data.helped.toFixed(1) : Math.round(data.helped)} s, the speed is derived from the acceleration, because ${data.from_wheels ? 'the wheels' : 'the speed signal'} provided no valid value.` : ''
  return pathFrom(data) + helped
}

function pathFrom(data: VehicleData): string {
  if (data.method === 'all') {
    const speed = data.from_wheels ? 'the wheels' : 'the speed signal'
    const wrong = data.scale === null ? 0 : (1 / data.scale - 1) * 100
    return `GPS and the sensors of the car together, with the speed from ${speed}.${Math.abs(wrong) < 0.05 ? '' : ` GPS shows that this speed is ${Math.abs(wrong).toFixed(1)} % too ${wrong > 0 ? 'high' : 'low'}, which is corrected.`}`
  }
  if (data.method === 'gps') return 'From GPS. While the car stands or parks, its direction is only rough.'
  if (data.method === 'straight') return 'Only the distance is known. To show curves, select a yaw rate or a steering signal.'
  const from = data.from_wheels ? 'the wheels' : 'speed'
  const drift = 'Good for single manoeuvres, not for a whole drive: the error grows with time.'
  if (data.method === 'wheels') return `Only from the wheels: the curves come from the difference between left and right. This is rough. ${drift}`
  if (data.method === 'lateral') return `From ${from} and the acceleration to the side. This is less accurate than a yaw rate, and slow curves require a steering signal. ${drift}`
  if (data.method === 'steering') return `From ${from} and steering. This is rougher than a yaw rate. ${drift}`
  return data.offset === null
    ? `From ${from} and yaw rate. The car does not stand still in this recording, so the error of the sensor is not removed. ${drift}`
    : `From ${from} and yaw rate. Sensor error of ${data.offset.toFixed(2)} °/s, measured at ${data.stops === 1 ? 'one stop' : `${data.stops} stops`}, is removed. ${drift}`
}

export const sameSetup = (a: Draft, b: VehicleSetup) => JSON.stringify([a.signals, a.adjust, a.options]) === JSON.stringify([b.signals, b.adjust, b.options])
