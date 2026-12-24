import type { Adjust, Group, SensorOptions, VehicleOptions, VehicleRole } from '../../api/types'
import { type Found, signalsOf, usable } from '../workspace/compare'
import { csvText } from './busTable'
import type { Draft } from './vehicle'

/**
 * The mapping: abstract signals on the one side, the signals of a car on the other. It does not matter whether those come
 * from a bus or from inside a control unit. As a file it is a table for Excel, with one row for each input. {n} stands for
 * the number of an object, so one row is enough for all of them.
 *
 * The names are those of ASAM OSI 3.7.0 (Open Simulation Interface), the messages HostVehicleData and SensorData.
 * OSI describes lane lines with points, but cameras send curves: these have names of their own.
 *
 * With several sensors, the name of the sensor comes first: sensor_data.front_radar.moving_object. Inside of the viewer it
 * is front_radar/object.
 */
const HOST: { input: string; role: VehicleRole; old: string; text: string }[] = [
  { input: 'host_vehicle_data.vehicle_motion.velocity.x', role: 'speed', old: 'host.speed', text: 'Speed of the own car. The most accurate one that there is, from a bus or from a control unit' },
  { input: 'host_vehicle_data.vehicle_motion.orientation_rate.yaw', role: 'yaw_rate', old: 'host.yaw_rate', text: 'Yaw rate' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_0.index_1.rotation_rate', role: 'wheel_speed_fl', old: 'host.wheel_speed_fl', text: 'Front left wheel, as rotation or as speed. Two wheels of an axle are needed, all four are best' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_0.index_0.rotation_rate', role: 'wheel_speed_fr', old: 'host.wheel_speed_fr', text: 'Front right wheel' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_1.rotation_rate', role: 'wheel_speed_rl', old: 'host.wheel_speed_rl', text: 'Rear left wheel' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_0.rotation_rate', role: 'wheel_speed_rr', old: 'host.wheel_speed_rr', text: 'Rear right wheel' },
  { input: 'host_vehicle_data.vehicle_steering.vehicle_steering_wheel.angle', role: 'steering', old: 'host.steering_wheel', text: 'Angle of the steering wheel' },
  { input: 'host_vehicle_data.vehicle_brake_system.pedal_position_brake', role: 'brake', old: 'host.brake', text: 'Brake pedal: its position, its pressure, or whether it is pressed. Values: 1=pressed' },
  { input: 'host_vehicle_data.vehicle_powertrain.gear_transmission', role: 'gear', old: 'host.gear', text: 'Gear. Less than 0 is reverse, or Values: 7=reverse' },
  { input: 'host_vehicle_data.vehicle_localization.geodetic_position.latitude', role: 'latitude', old: 'host.latitude', text: 'GPS latitude' },
  { input: 'host_vehicle_data.vehicle_localization.geodetic_position.longitude', role: 'longitude', old: 'host.longitude', text: 'GPS longitude' },
]
export const inputOf = (role: VehicleRole) => HOST.find((x) => x.role === role)!.input
const DATA = 'sensor_data'
const MOVING = `${DATA}.moving_object`
export const OBJECT = {
  distance_x: { osi: 'base.position.x', label: 'Distance ahead', text: 'Distance ahead of the sensor' },
  distance_y: { osi: 'base.position.y', label: 'Distance to the side', text: 'Distance to the side' },
  distance_z: { osi: 'base.position.z', label: 'Height above sensor', text: 'Height of the middle of the object above the sensor. Without it, the object stands on the road' },
  speed_x: { osi: 'base.velocity.x', label: 'Speed ahead', text: 'Speed in the same direction as the distance ahead' },
  speed_y: { osi: 'base.velocity.y', label: 'Speed to the side', text: 'Speed to the side' },
  type: { osi: 'candidate.type', label: 'Type', text: 'Type. Values: 1=car|2=truck|3=motorcycle|4=bicycle|5=pedestrian' },
  valid: { osi: 'header.existence_probability', label: 'Is there', text: 'Whether there is an object: 0 is none. Values: 0=invalid' },
  length: { osi: 'base.dimension.length', label: 'Length', text: 'Length of the object' },
  width: { osi: 'base.dimension.width', label: 'Width', text: 'Width of the object' },
  height: { osi: 'base.dimension.height', label: 'Height', text: 'Height of the object. Without it, a usual one for the type is drawn in 3D' },
  heading: { osi: 'base.orientation.yaw', label: 'Direction', text: 'Direction of the object. 0 is where the sensor looks' },
  id: { osi: 'header.tracking_id', label: 'ID', text: `ID of the object. Needed when all objects are sent in the same message, one after the other: then write ${MOVING}.header.tracking_id, ${MOVING}.base.position.x and so on, without {n}` },
}
export const LINE = {
  offset: { label: 'Distance (c0)', text: 'Distance to the line at the camera' },
  angle: { label: 'Angle (c1)', text: 'Angle to the line' },
  curvature: { label: 'Curvature', text: 'Curvature. If the signal is c2 of c0 + c1 x + c2 x² + c3 x³, the factor is 2' },
  curvature_change: { label: 'Change of it', text: 'Change of the curvature. For c3 the factor is 6' },
  range: { label: 'Seen up to', text: 'How far the line is seen' },
  valid: { label: 'Is there', text: 'Whether there is a line. Values: 0=invalid' },
}
export const LINES = { left: 'Left', right: 'Right', next_left: 'Next one on the left', next_right: 'Next one on the right' }
export type ObjectValue = keyof typeof OBJECT
export type LineValue = keyof typeof LINE
export type Side = keyof typeof LINES
const OBJECT_VALUES = Object.keys(OBJECT) as ObjectValue[]
const LINE_VALUES = Object.keys(LINE) as LineValue[]
const SIDES = Object.keys(LINES) as Side[]

type Option = { name: string; key: keyof VehicleOptions; text: string } & ({ words: [string, string] } | { min: number; max: number })
const OPTIONS: Option[] = [
  { name: 'option.wheelbase', key: 'wheelbase', min: 0.5, max: 15, text: 'From the front axle to the rear axle, in m' },
  { name: 'option.track_width', key: 'track', min: 0.5, max: 3, text: 'From the left wheel to the right wheel, in m' },
  { name: 'option.wheel_radius', key: 'wheel_radius', min: 0.1, max: 1, text: 'In m. Only for wheels in rpm or rad/s' },
  { name: 'option.speed_from', key: 'speed_signal', words: ['wheels', 'signal'], text: 'Speed of the own car, when both are there: wheels (wheel_data) or signal (velocity.x)' },
  { name: 'option.steering_ratio', key: 'ratio', min: 0.5, max: 50, text: 'How far the steering wheel turns for 1° at the front wheels' },
  { name: 'option.yaw_rate_positive', key: 'yaw_right', words: ['left', 'right'], text: 'Side of a positive yaw rate: left or right' },
  { name: 'option.steering_positive', key: 'steering_right', words: ['left', 'right'], text: 'Side of a positive steering angle: left or right' },
  { name: 'option.objects_positive', key: 'objects_right', words: ['left', 'right'], text: 'Side of a positive distance to an object: left or right' },
  { name: 'option.objects_speed', key: 'objects_ground', words: ['relative', 'ground'], text: 'Speed of objects: relative to the own car, or over ground' },
  { name: 'option.objects_distance_to', key: 'objects_center', words: ['side', 'center'], text: 'Distances to the closest side of the object, or to its center' },
  { name: 'option.objects_from', key: 'objects_from', min: -10, max: 20, text: 'Where the distances start, in m ahead of the rear axle' },
  { name: 'option.objects_from_height', key: 'objects_from_z', min: -1, max: 5, text: 'Where the heights above the sensor start, in m above the middle of the rear axle' },
  { name: 'option.lanes_positive', key: 'lanes_right', words: ['left', 'right'], text: 'Side of a positive distance to a line: left or right' },
  { name: 'option.lanes_from', key: 'lanes_from', min: -10, max: 20, text: 'Where the lines are measured from, in m ahead of the rear axle' },
]

type SensorOption = { name: string; key: keyof SensorOptions; text: string } & ({ words: [string, string] } | { min: number; max: number })
const SENSOR_OPTIONS: SensorOption[] = [
  { name: 'mounting_position.position.x', key: 'x', min: -20, max: 20, text: 'Where the sensor is, in m ahead of the rear axle' },
  { name: 'mounting_position.position.y', key: 'y', min: -5, max: 5, text: 'Where the sensor is, in m to the left of the middle of the car' },
  { name: 'mounting_position.position.z', key: 'z', min: -1, max: 5, text: 'Where the sensor is, in m above the middle of the rear axle. Only needed for heights above the sensor' },
  { name: 'mounting_position.orientation.yaw', key: 'yaw', min: -180, max: 180, text: 'Where it looks: 0 is ahead, 90 deg to the left. 0 too, if it sends its values in the directions of the car' },
  { name: 'option.objects_positive', key: 'objects_right', words: ['left', 'right'], text: 'Side of a positive distance to an object: left or right' },
  { name: 'option.objects_speed', key: 'objects_ground', words: ['relative', 'ground'], text: 'Speed of objects: relative to the own car, or over ground' },
  { name: 'option.objects_distance_to', key: 'objects_center', words: ['side', 'center'], text: 'Distances to the closest side of the object, or to its center' },
  { name: 'option.lanes_positive', key: 'lanes_right', words: ['left', 'right'], text: 'Side of a positive distance to a line: left or right' },
]
export const NEW_SENSOR: SensorOptions = { x: 3.65, y: 0, z: 0.2, yaw: 0, objects_right: false, objects_ground: false, objects_center: false, lanes_right: false }
export const MOST_SENSORS = 20
/** Names that would be mixed up with something else. */
const TAKEN = new Set(['moving_object', 'lane', 'lane_boundary', 'mounting_position', 'option', 'constructor'])
export const isSensorName = (name: string) => /^[a-z][a-z0-9_]{0,31}$/.test(name) && !TAKEN.has(name)

/** front_radar/object.3.distance_x: the sensor, and what it sees. */
export function splitKey(key: string): { sensor: string; rest: string } {
  const at = key.indexOf('/')
  return { sensor: key.slice(0, Math.max(at, 0)), rest: key.slice(at + 1) }
}
const inFront = (sensor: string) => (sensor ? `${sensor}/` : '')
/** How a sensor measures. Signals without the name of a sensor have options of their own. */
export const optionsOf = (options: VehicleOptions, sensor: string): SensorOptions =>
  (sensor ? options.sensors[sensor] ?? NEW_SENSOR
    : { x: options.objects_from, y: 0, z: options.objects_from_z, yaw: 0, objects_right: options.objects_right, objects_ground: options.objects_ground, objects_center: options.objects_center, lanes_right: options.lanes_right })
/** All sensors of a mapping. '' stands for the signals without the name of a sensor. */
export function sensorsOf({ signals, options }: Pick<Draft, 'signals' | 'options'>): string[] {
  const used = new Set(Object.keys(signals).filter(isAround).map((key) => splitKey(key).sensor))
  return [...new Set([...(used.has('') ? [''] : []), ...Object.keys(options.sensors), ...used])]
}

const NAMES = new WeakMap<Group[], Map<string, Found[]>>()

/** All signals with numbers by their names. Only made once, because a recording can have 500,000 of them. */
function byName(groups: Group[]): Map<string, Found[]> {
  let index = NAMES.get(groups)
  if (!index) {
    index = new Map()
    for (const group of groups) for (const signal of group.signals) {
      if (!usable(signal, group)) continue
      const list = index.get(signal.name)
      if (list) list.push({ signal, group })
      else index.set(signal.name, [{ signal, group }])
    }
    NAMES.set(groups, index)
  }
  return index
}

const N = '{n}'
type Matcher = (text: string) => number | null | undefined // the number, null: no number needed, undefined: does not match

function matcher(pattern: string): Matcher {
  if (!pattern) return () => null
  if (!pattern.includes(N)) return (text) => (text === pattern ? null : undefined)
  const parts = pattern.split(N)
  const expression = new RegExp(`^${parts.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('(\\d{1,3})')}$`)
  return (text) => {
    if (!text.startsWith(parts[0]!)) return undefined
    const numbers = expression.exec(text)?.slice(1).map(Number)
    return numbers?.every((n) => n === numbers[0]) ? numbers[0]! : undefined
  }
}

export interface Resolved { found: Map<string, Found>; unclear: Found[] }

/** The signals that a row of the mapping means, by the number of the object. '' when there is no {n}. */
export function resolve(signal: string, message: string, channel: string, groups: Group[]): Resolved {
  const all = new Map<string, Found[]>()
  const [name, group] = [matcher(signal), matcher(message)]
  const index = byName(groups)
  const names = signal.includes(N) ? index : ([[signal, index.get(signal) ?? []]] as [string, Found[]][])
  for (const [text, list] of names) {
    const a = name(text)
    if (a === undefined) continue
    for (const x of list) {
      const b = group(x.group.name)
      if (b === undefined || (channel && x.group.source !== channel) || (a !== null && b !== null && a !== b)) continue
      const key = String(a ?? b ?? '')
      const same = all.get(key)
      if (same) same.push(x)
      else all.set(key, [x])
    }
  }
  const result: Resolved = { found: new Map(), unclear: [] }
  for (const [key, list] of [...all].sort(([a], [b]) => Number(a) - Number(b))) {
    if (list.length === 1) result.found.set(key, list[0]!)
    else result.unclear.push(list[0]!)
  }
  return result
}

/** The text with {n} in place of one of its numbers, for each of them. */
const patternsOf = (text: string, n?: number) =>
  [...text.matchAll(/\d+/g)].filter((m) => m[0].length <= 3 && (n === undefined || Number(m[0]) === n)).map((m) => text.slice(0, m.index) + N + text.slice(m.index + m[0].length))

function guesses({ signal, group }: Found, n?: number): [string, string][] {
  const [names, messages] = [patternsOf(signal.name, n), patternsOf(group.name, n)]
  return [
    ...names.flatMap((x): [string, string][] => [[x, ''], ...messages.map((m): [string, string] => [x, m]), [x, group.name]]),
    ...messages.map((m): [string, string] => [signal.name, m]),
  ]
}

/** One signal was chosen for one object: those of the other objects are called alike. */
export function others(chosen: Found, groups: Group[], listed = false): Map<string, Found> {
  if (listed) return new Map([['', chosen]]) // one message for all objects
  let best = new Map<string, Found>()
  for (const [name, message] of guesses(chosen)) {
    const { found } = resolve(name, message, chosen.group.source, groups)
    if (found.size > best.size && [...found.values()].some((x) => x.signal.id === chosen.signal.id)) best = found
  }
  if (best.size > 1) return best
  const own = /(?:obj|object|target|tgt|track|trk)[a-z]*[ _]?(\d{1,3})/i.exec(chosen.signal.name)
  return new Map([[own ? String(Number(own[1])) : '', chosen]])
}

/** The signals of the objects of a sensor, by their number: object.3.distance_x is in '3'. */
export function ofObjects(signals: Record<string, string>, value: ObjectValue, sensor = ''): Map<string, string> {
  const found = new Map<string, string>()
  for (const [key, id] of Object.entries(signals)) {
    const parts = key.split('.')
    if (parts[0] === `${inFront(sensor)}object` && parts.at(-1) === value) found.set(parts.length === 3 ? parts[1]! : '', id)
  }
  return new Map([...found].sort(([a], [b]) => Number(a) - Number(b)))
}
export const objectKey = (n: string, value: ObjectValue, sensor = '') => `${inFront(sensor)}object.${n && `${n}.`}${value}`
export const laneKey = (side: Side, value: LineValue, sensor = '') => `${inFront(sensor)}lane.${side}.${value}`
export const isAround = (key: string) => key.includes('.')

/** Without the signals of these inputs. */
export function without(draft: Draft, gone: (key: string) => boolean): Pick<Draft, 'signals' | 'adjust'> {
  const keep = <T,>(all: Record<string, T>) => Object.fromEntries(Object.entries(all).filter(([key]) => !gone(key)))
  return { signals: keep(draft.signals), adjust: keep(draft.adjust) }
}

/** How the values of objects and lines are called in the file. */
export const objectInput = (n: string, value: ObjectValue, sensor = '') => `${sensor ? `${DATA}.${sensor}.moving_object` : MOVING}${n && `.${n}`}.${OBJECT[value].osi}`
export const laneInput = (side: Side, value: LineValue, sensor = '') => `${sensor && `${DATA}.${sensor}.`}lane.${side}.${value}`

const SENSOR = /^sensor_data\.([^.]+)\.((?:moving_object|lane|mounting_position|option)\..+)$/
/** The sensor whose name is in this input, and the rest of it. */
function sensorIn(input: string): { sensor: string; rest: string } {
  const [, sensor, rest] = SENSOR.exec(input) ?? []
  return sensor ? { sensor, rest: rest!.startsWith('moving_object') ? `${DATA}.${rest}` : rest! } : { sensor: '', rest: input }
}

/** The key of an input: speed, object.{n}.distance_x, lane.left.offset. The names of earlier versions are known too. */
export function keyOf(input: string): string | null {
  const { sensor, rest } = sensorIn(input)
  if (sensor && !isSensorName(sensor)) return null
  const host = HOST.find((x) => x.input === input || x.old === input)
  if (host) return host.role
  const [, n = '', name] = /^sensor_data\.moving_object(?:\.(\{n\}|\d{1,3}))?\.(.+)$/.exec(rest) ?? []
  const value = name && OBJECT_VALUES.find((v) => OBJECT[v].osi === name)
  if (value) return objectKey(n, value, sensor)
  const [, group, last] = /^(object(?:\.(?:\{n\}|\d{1,3}))?|lane\.(?:left|right|next_left|next_right))\.(\w+)$/.exec(rest) ?? []
  return group && Object.hasOwn(group.startsWith('lane') ? LINE : OBJECT, last!) ? inFront(sensor) + rest : null
}

const HEAD = ['input', 'signal', 'message', 'channel', 'factor', 'offset', 'unit', 'values', 'description']

/** A table with every input. What has no signal is empty, so that it can be filled in. */
export function writeMapping(draft: Draft, groups: Group[]): string {
  const index = signalsOf(groups)
  const row = (input: string, text: string, signal = '', message = '', channel = '', adjust?: Adjust) => [
    input, signal, message, channel, adjust && adjust.factor !== 1 ? String(adjust.factor) : '', adjust?.offset ? String(adjust.offset) : '', adjust?.unit ?? '',
    Object.entries(adjust?.values ?? {}).map(([n, x]) => `${n}=${x}`).join('|'), text,
  ]
  const one = (input: string, key: string, text: string) => {
    const x = index.get(draft.signals[key] ?? '')
    return row(input, text, x?.signal.name, x?.group.name, x?.group.source, draft.adjust[key])
  }
  const rows = HOST.map(({ input, role, text }) => one(input, role, text))
  const note = 'Write it in the column "signal"'
  const optionRow = (name: string, o: Option | SensorOption, value: unknown) =>
    row(name, `${o.text}. ${note}`, 'words' in o ? o.words[value ? 1 : 0] : String(value), '', '', o.key === 'yaw' ? { factor: 1, offset: 0, unit: 'deg', values: {} } : undefined)
  const seenBy = (sensor: string) => {
    const listed = OBJECT_VALUES.some((v) => ofObjects(draft.signals, v, sensor).has(''))
    for (const value of OBJECT_VALUES) {
      const text = OBJECT[value].text.replaceAll(MOVING, sensor ? `${DATA}.${sensor}.moving_object` : MOVING)
      const all = [...ofObjects(draft.signals, value, sensor)].flatMap(([n, id]) => { const x = index.get(id); return x ? [[n, x] as const] : [] })
      const adjusts = new Set(all.map(([n]) => JSON.stringify(draft.adjust[objectKey(n, value, sensor)] ?? null)))
      const pattern = all.length > 1 && all.every(([n]) => n) && adjusts.size === 1 && patternOf(all, groups)
      if (pattern) rows.push(row(objectInput(N, value, sensor), text, pattern[0], pattern[1], all[0]![1].group.source, draft.adjust[objectKey(all[0]![0], value, sensor)]))
      else if (all.length) rows.push(...all.map(([n]) => one(objectInput(n, value, sensor), objectKey(n, value, sensor), text)))
      else rows.push(row(objectInput(listed ? '' : N, value, sensor), text))
    }
    for (const side of SIDES) for (const value of LINE_VALUES) rows.push(one(laneInput(side, value, sensor), laneKey(side, value, sensor), `${LINES[side]}: ${LINE[value].text}`))
  }
  const sensors = sensorsOf(draft)
  const unnamed = !sensors.length || sensors.includes('') // otherwise its rows would only be in the way
  if (unnamed) seenBy('')
  for (const o of OPTIONS) if (unnamed || !/^(objects|lanes)_/.test(o.key)) rows.push(optionRow(o.name, o, draft.options[o.key]))
  for (const sensor of sensors.filter(Boolean)) {
    for (const o of SENSOR_OPTIONS) rows.push(optionRow(`${DATA}.${sensor}.${o.name}`, o, optionsOf(draft.options, sensor)[o.key]))
    seenBy(sensor)
  }
  return csvText([HEAD, ...rows])
}

/** One row for all objects, if it finds exactly these signals again. */
function patternOf(all: (readonly [string, Found])[], groups: Group[]): [string, string] | null {
  const [n, first] = all[0]!
  for (const [name, message] of guesses(first, Number(n))) {
    const { found, unclear } = resolve(name, message, first.group.source, groups)
    if (!unclear.length && found.size === all.length && all.every(([k, x]) => found.get(k)?.signal.id === x.signal.id)) return [name, message]
  }
  return null
}

/** The cells of a table. Excel saves it with ; or , or tabs, depending on the country. */
export function readTable(text: string): string[][] {
  const start = text.split(/\r?\n/).find((x) => x.trim() && !x.startsWith('#')) ?? ''
  const mark = [';', '\t', ','].reduce((a, b) => (start.split(b).length > start.split(a).length ? b : a))
  const rows: string[][] = [[]]
  let cell = ''
  let quoted = false
  const end = () => { rows.at(-1)!.push(cell.trim()); cell = '' }
  for (let i = 0; i < text.length; i++) {
    const c = text[i]!
    if (quoted) {
      if (c !== '"') cell += c
      else if (text[i + 1] === '"') { cell += '"'; i++ }
      else quoted = false
    } else if (c === '"' && !cell.trim()) { quoted = true; cell = '' }
    else if (c === mark) end()
    else if (c === '\n') { end(); rows.push([]) }
    else if (c !== '\r') cell += c
  }
  end()
  return rows
}

const numberOf = (text: string) => { const n = Number(text.replace(',', '.')); return text && Number.isFinite(n) ? n : null }
export class MappingError extends Error {}

/** Fills the inputs with the signals of this recording. What does not fit is told, with its line. */
export function readMapping(text: string, groups: Group[], options: VehicleOptions): { draft: Draft; problems: string[] } {
  const table = readTable(text.replace(/^\uFEFF/, ''))
  const at = table.findIndex((cells) => cells.some((x) => x.toLowerCase() === 'input'))
  const head = table[at]?.map((x) => x.toLowerCase()) ?? []
  if (at < 0 || !head.includes('signal')) throw new MappingError('This is not a mapping. It needs a first row with the columns “input” and “signal”. “Save mapping” gives you a file to start with.')
  const draft: Draft = { signals: {}, adjust: {}, options: { ...options, sensors: {} } }
  const mounting = new Map<string, SensorOptions>()
  const problems: string[] = []
  table.slice(at + 1).forEach((cells, i) => {
    const cell = (name: string) => cells[head.indexOf(name)] ?? ''
    const [input, signal] = [cell('input').toLowerCase(), cell('signal')]
    if (!input || input.startsWith('#') || !signal) return
    const problem = (what: string) => problems.push(`Line ${at + i + 2}, ${input}: ${what}`)

    const { sensor, rest } = sensorIn(input)
    if (sensor && !isSensorName(sensor)) return problem('write the name of the sensor with a to z, 0 to 9 and _, with at most 32 of them.')
    const option = sensor ? SENSOR_OPTIONS.find((o) => o.name === rest) : OPTIONS.find((o) => o.name === input)
    if (option) {
      let value: boolean | number
      if ('words' in option) {
        const word = option.words.indexOf(signal.toLowerCase())
        if (word < 0) return problem(`write ${option.words.join(' or ')}.`)
        value = word === 1
      } else {
        const n = numberOf(signal)
        const unit = cell('unit').toLowerCase()
        // OSI has radians, people think in degrees. 1 could be both, so it is not guessed.
        if (option.key === 'yaw' && n && !['deg', '°', 'rad'].includes(unit)) return problem('write deg or rad in the column “unit”.')
        value = option.key === 'yaw' && unit === 'rad' ? Number((((n ?? NaN) * 180) / Math.PI).toFixed(4)) : n ?? NaN
        if (!(value >= option.min && value <= option.max)) return problem(`write a number from ${option.min} to ${option.max}${option.key === 'yaw' ? ' deg' : ''}.`)
      }
      if (sensor) mounting.set(sensor, { ...(mounting.get(sensor) ?? NEW_SENSOR), [option.key]: value })
      else Object.assign(draft.options, { [option.key]: value })
      return
    }

    const name = keyOf(input)
    if (!name) return problem('this input is not known.')
    if (sensor && !draft.options.sensors[sensor] && Object.keys(draft.options.sensors).length >= MOST_SENSORS) return problem(`there can be ${MOST_SENSORS} sensors at most.`)
    const object = /^object(?:\.(\{n\}|\d{1,3}))?\.(\w+)$/.exec(splitKey(name).rest)
    const [message, channel] = [cell('message'), cell('channel')]
    const many = object?.[1] === N
    const uses = signal.includes(N) || message.includes(N)
    if (many !== uses) return problem(many ? 'the signal or the message needs {n} too, for the number of the object.' : 'only an input with {n} can have signals with {n}.')

    const [factor, offset] = [cell('factor'), cell('offset')].map((x) => (x ? numberOf(x) : undefined))
    if (factor === null || offset === null) return problem('the factor or the offset is not a number.')
    const values: Record<string, string> = {}
    for (const part of cell('values').split('|').filter((x) => x.trim())) {
      const [, number, meaning] = /^\s*([^=]+?)\s*=\s*(.+?)\s*$/.exec(part) ?? []
      if (!number || numberOf(number) === null) return problem('write the values like 1=car|2=truck.')
      values[String(numberOf(number))] = meaning!
    }
    const adjust: Adjust = { factor: factor ?? 1, offset: offset ?? 0, unit: cell('unit'), values }
    const adjusted = adjust.factor !== 1 || adjust.offset !== 0 || adjust.unit || Object.keys(values).length > 0

    const { found, unclear } = resolve(signal, message, channel, groups)
    if (!found.size) return problem(unclear.length ? `${signal} is in several messages. Fill in the message or the channel.` : `${signal}${message && ` in ${message}`} is not in this recording.`)
    if (unclear.length) problem(`${unclear.map((x) => x.signal.name).slice(0, 3).join(', ')} is in several messages and was left out.`)
    for (const [n, x] of found) {
      const key = object ? objectKey(many ? n : object[1] ? String(Number(object[1])) : '', object[2] as ObjectValue, sensor) : name
      draft.signals[key] = x.signal.id
      if (adjusted) draft.adjust[key] = adjust
    }
    if (sensor) draft.options.sensors[sensor] ??= NEW_SENSOR
  })
  // A sensor without any signal does not exist. Its rows about the place can come before or after the signals.
  for (const sensor of Object.keys(draft.options.sensors)) draft.options.sensors[sensor] = { ...(mounting.get(sensor) ?? NEW_SENSOR) }
  return { draft, problems }
}
