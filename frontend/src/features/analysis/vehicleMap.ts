import type { Adjust, Group, SensorOptions, VehicleOptions, VehicleRole } from '../../api/types'
import { type Found, signalsOf, usable } from '../workspace/compare'
import { csvText } from './busTable'
import { type Draft, isAdjusted, NO_ADJUST } from './vehicle'
import { type FunctionName, FUNCTION_NAMES, FUNCTIONS, type Kind, KIND_NAMES, type KindName, KINDS, SENSOR_KINDS, type Side, SIDES, valuesOf } from './vehicleInputs'

/**
 * The mapping: abstract signals on the one side, the signals of a car on the other. It does not matter whether those come
 * from a bus or from inside a control unit. As a file it is a table for Excel, with one row for each input. {n} stands for
 * the number of an object, so one row is enough for all of them.
 *
 * The names are those of ASAM OSI 3.7.0 (Open Simulation Interface), the messages HostVehicleData and SensorData.
 * OSI describes lane lines with points, but cameras send curves: these have names of their own. All of them are in vehicleInputs.ts.
 *
 * With several sensors, the name of the sensor comes first: sensor_data.front_radar.moving_object. Inside of the viewer it
 * is front_radar/object. The functions of the car belong to no sensor: function.aeb.state.
 */
const HOST: { input: string; role: VehicleRole; old: string; text: string }[] = [
  { input: 'host_vehicle_data.vehicle_motion.velocity.x', role: 'speed', old: 'host.speed', text: 'Speed of the own car. The most accurate one that there is, from a bus or from a control unit' },
  { input: 'host_vehicle_data.vehicle_motion.orientation_rate.yaw', role: 'yaw_rate', old: 'host.yaw_rate', text: 'Yaw rate' },
  { input: 'host_vehicle_data.vehicle_motion.acceleration.x', role: 'acceleration_x', old: 'host.acceleration_x', text: 'Longitudinal acceleration, positive when the car speeds up. For the speed while all wheels slip' },
  { input: 'host_vehicle_data.vehicle_motion.acceleration.y', role: 'acceleration_y', old: 'host.acceleration_y', text: 'Lateral acceleration. For the curves, when there is no yaw rate' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_0.index_1.rotation_rate', role: 'wheel_speed_fl', old: 'host.wheel_speed_fl', text: 'Front left wheel, as rotation or as speed. Two wheels of an axle are needed, all four are best' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_0.index_0.rotation_rate', role: 'wheel_speed_fr', old: 'host.wheel_speed_fr', text: 'Front right wheel' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_1.rotation_rate', role: 'wheel_speed_rl', old: 'host.wheel_speed_rl', text: 'Rear left wheel' },
  { input: 'host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_0.rotation_rate', role: 'wheel_speed_rr', old: 'host.wheel_speed_rr', text: 'Rear right wheel' },
  { input: 'host_vehicle_data.vehicle_steering.vehicle_steering_wheel.angle', role: 'steering', old: 'host.steering_wheel', text: 'Angle of the steering wheel' },
  { input: 'host_vehicle_data.vehicle_steering.vehicle_steering_wheel.angular_speed', role: 'steering_speed', old: 'host.steering_speed', text: 'How fast the steering wheel is turned, in deg/s' },
  { input: 'host_vehicle_data.vehicle_brake_system.pedal_position_brake', role: 'brake', old: 'host.brake', text: 'Brake pedal: its position, its pressure, or whether it is pressed. Values: 1=pressed' },
  { input: 'host_vehicle_data.vehicle_brake_system.brake_pressure', role: 'brake_pressure', old: 'host.brake_pressure', text: 'Pressure in the brakes, in bar. It also rises when ACC or AEB brakes. Not from OSI' },
  { input: 'host_vehicle_data.vehicle_brake_system.pedal_pressure', role: 'pedal_pressure', old: 'host.pedal_pressure', text: 'Brake pressure from the foot of the driver, in bar: often that of the master cylinder. Not from OSI' },
  { input: 'host_vehicle_data.vehicle_powertrain.gear_transmission', role: 'gear', old: 'host.gear', text: 'Gear. Less than 0 is reverse, or Values: 7=reverse' },
  { input: 'host_vehicle_data.vehicle_localization.geodetic_position.latitude', role: 'latitude', old: 'host.latitude', text: 'GPS latitude' },
  { input: 'host_vehicle_data.vehicle_localization.geodetic_position.longitude', role: 'longitude', old: 'host.longitude', text: 'GPS longitude' },
  // OSI has these names in LightState, but only for other vehicles. Those of the single lamps are not from OSI.
  { input: 'host_vehicle_data.light_state.indicator_state', role: 'turn_signal', old: 'host.turn_signal', text: 'Turn signal as one state. Values: 0=off|1=left|2=right|3=hazard' },
  { input: 'host_vehicle_data.light_state.indicator_left', role: 'turn_left', old: 'host.turn_left', text: 'Left turn lamp: whether it is on. If it flashes in the signal, it flashes in the picture. Not from OSI' },
  { input: 'host_vehicle_data.light_state.indicator_right', role: 'turn_right', old: 'host.turn_right', text: 'Right turn lamp: whether it is on. Not from OSI' },
  { input: 'host_vehicle_data.light_state.hazard_lights', role: 'hazard', old: 'host.hazard', text: 'Hazard lights: whether they are on. Not from OSI' },
  { input: 'host_vehicle_data.light_state.head_light', role: 'low_beam', old: 'host.low_beam', text: 'Low beam: whether it is on. One signal for all headlights can be used for the low and the high beam. Values: 0=off|1=on' },
  { input: 'host_vehicle_data.light_state.high_beam', role: 'high_beam', old: 'host.high_beam', text: 'High beam: whether it is on. Values: 0=off|1=on' },
  { input: 'host_vehicle_data.light_state.front_fog_light', role: 'fog_front', old: 'host.fog_front', text: 'Front fog light: whether it is on' },
  { input: 'host_vehicle_data.light_state.rear_fog_light', role: 'fog_rear', old: 'host.fog_rear', text: 'Rear fog light: whether it is on' },
  { input: 'host_vehicle_data.light_state.brake_light_state', role: 'brake_light', old: 'host.brake_light', text: 'Brake light: whether it is on. It is also on when ACC or AEB brakes, and not the driver' },
  { input: 'host_vehicle_data.vehicle_powertrain.motor.rpm', role: 'engine_speed', old: 'host.engine_speed', text: 'Speed of the engine, in rpm' },
  { input: 'host_vehicle_data.instrument_cluster.power', role: 'power', old: 'host.power', text: 'Power of the electric motor in kW: positive while it drives, less than 0 while it charges the battery. Otherwise use the Factor -1. Not from OSI, as all the others of the dashboard' },
  { input: 'host_vehicle_data.instrument_cluster.fuel_level', role: 'fuel_level', old: 'host.fuel_level', text: 'Fuel in the tank, in %. For litres, use the Unit % and the Factor 100 / size of the tank' },
  { input: 'host_vehicle_data.instrument_cluster.battery_level', role: 'battery_level', old: 'host.battery_level', text: 'State of charge of the high voltage battery, in %. The one that the driver sees, if there is one' },
  { input: 'host_vehicle_data.instrument_cluster.range', role: 'range', old: 'host.range', text: 'How far the car can still drive' },
  { input: 'host_vehicle_data.instrument_cluster.odometer', role: 'odometer', old: 'host.odometer', text: 'Mileage: how far the car has driven in its life' },
  { input: 'host_vehicle_data.instrument_cluster.outside_temperature', role: 'outside_temperature', old: 'host.outside_temperature', text: 'Temperature of the air outside' },
  { input: 'host_vehicle_data.instrument_cluster.coolant_temperature', role: 'coolant_temperature', old: 'host.coolant_temperature', text: 'Temperature of the coolant of the engine' },
  { input: 'host_vehicle_data.instrument_cluster.battery_temperature', role: 'battery_temperature', old: 'host.battery_temperature', text: 'Temperature of the high voltage battery' },
  { input: 'host_vehicle_data.instrument_cluster.ready', role: 'ready', old: 'host.ready', text: 'Electric car: whether it is ready to drive. Values: 0=off|1=on' },
  { input: 'host_vehicle_data.instrument_cluster.engine_warning', role: 'check_engine', old: 'host.check_engine', text: 'Engine warning lamp (MIL): whether it is on. Values: 0=off|1=on' },
  { input: 'host_vehicle_data.instrument_cluster.oil_pressure_warning', role: 'oil_pressure', old: 'host.oil_pressure', text: 'Oil pressure warning lamp: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.coolant_warning', role: 'coolant_hot', old: 'host.coolant_hot', text: 'Warning lamp of the coolant temperature: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.charging_warning', role: 'charging', old: 'host.charging', text: 'Warning lamp of the 12 V battery or its charging: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.brake_warning', role: 'brake_system', old: 'host.brake_system', text: 'Brake warning lamp: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.parking_brake', role: 'parking_brake', old: 'host.parking_brake', text: 'Parking brake: whether it is applied' },
  { input: 'host_vehicle_data.instrument_cluster.abs_warning', role: 'abs', old: 'host.abs', text: 'ABS warning lamp: whether it is on. Not whether the ABS works at this moment' },
  { input: 'host_vehicle_data.instrument_cluster.esc_warning', role: 'esc', old: 'host.esc', text: 'ESC warning lamp: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.airbag_warning', role: 'airbag', old: 'host.airbag', text: 'Airbag warning lamp: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.seat_belt_warning', role: 'seat_belt', old: 'host.seat_belt', text: 'Seat belt warning lamp: on while it is not fastened. Values: 0=on|1=off for a signal that is 1 when it is fastened' },
  { input: 'host_vehicle_data.instrument_cluster.tyre_pressure_warning', role: 'tyre_pressure', old: 'host.tyre_pressure', text: 'Tyre pressure warning lamp: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.low_fuel_warning', role: 'fuel_low', old: 'host.fuel_low', text: 'Low fuel warning lamp: whether it is on' },
  { input: 'host_vehicle_data.instrument_cluster.door_open', role: 'door_open', old: 'host.door_open', text: 'Whether any door is open' },
  { input: 'host_vehicle_data.instrument_cluster.door_front_left_open', role: 'door_fl', old: 'host.door_fl', text: 'Front left door: whether it is open. Values: 0=off|1=on, or 0=on|1=off for a signal that is 1 when it is closed' },
  { input: 'host_vehicle_data.instrument_cluster.door_front_right_open', role: 'door_fr', old: 'host.door_fr', text: 'Front right door: whether it is open' },
  { input: 'host_vehicle_data.instrument_cluster.door_rear_left_open', role: 'door_rl', old: 'host.door_rl', text: 'Rear left door: whether it is open' },
  { input: 'host_vehicle_data.instrument_cluster.door_rear_right_open', role: 'door_rr', old: 'host.door_rr', text: 'Rear right door: whether it is open' },
  { input: 'host_vehicle_data.instrument_cluster.trunk_open', role: 'trunk', old: 'host.trunk', text: 'Trunk: whether it is open' },
  { input: 'host_vehicle_data.instrument_cluster.hood_open', role: 'hood', old: 'host.hood', text: 'Hood over the engine: whether it is open' },
  { input: 'host_vehicle_data.instrument_cluster.power_limited', role: 'power_limited', old: 'host.power_limited', text: 'Electric car: whether its power is limited' },
  { input: 'host_vehicle_data.instrument_cluster.electric_system_warning', role: 'ev_system', old: 'host.ev_system', text: 'Electric car: warning lamp of its electric system' },
]
export const inputOf = (role: VehicleRole) => HOST.find((x) => x.role === role)!.input
const DATA = 'sensor_data'
const HOST_DATA = 'host_vehicle_data'
const SIDE_NAMES = Object.keys(SIDES) as Side[]
export const kindOf = (kind: KindName): Kind => KINDS[kind]

type Option = { name: string; key: keyof VehicleOptions; text: string } & ({ words: [string, string] } | { min: number; max: number })
const OPTIONS: Option[] = [
  { name: 'option.wheelbase', key: 'wheelbase', min: 0.5, max: 15, text: 'From the front axle to the rear axle, in m' },
  { name: 'option.track_width', key: 'track', min: 0.5, max: 3, text: 'From the left wheel to the right wheel, in m' },
  { name: 'option.wheel_radius', key: 'wheel_radius', min: 0.1, max: 1, text: 'In m. Only for wheels in rpm or rad/s' },
  { name: 'option.speed_from', key: 'speed_signal', words: ['wheels', 'signal'], text: 'Speed of the own car, when both are there: wheels (wheel_data) or signal (velocity.x)' },
  { name: 'option.steering_ratio', key: 'ratio', min: 0.5, max: 50, text: 'How far the steering wheel turns for 1° at the front wheels' },
  { name: 'option.yaw_rate_positive', key: 'yaw_right', words: ['left', 'right'], text: 'Side of a positive yaw rate: left or right' },
  { name: 'option.steering_positive', key: 'steering_right', words: ['left', 'right'], text: 'Side of a positive steering angle: left or right' },
  { name: 'option.lateral_acceleration_positive', key: 'acceleration_right', words: ['left', 'right'], text: 'Side of a positive lateral acceleration: left or right. In a curve to the left, it is to the left' },
  { name: 'option.objects_positive', key: 'objects_right', words: ['left', 'right'], text: 'Side of a positive distance to an object, sign, light or point of the free space: left or right' },
  { name: 'option.objects_speed', key: 'objects_ground', words: ['relative', 'ground'], text: 'Speed of objects: relative to the own car, or over ground' },
  { name: 'option.objects_distance_to', key: 'objects_center', words: ['side', 'center'], text: 'Distances to the closest side of the object, or to its center. The reference_point says it better, if there is one' },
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
  { name: 'option.objects_positive', key: 'objects_right', words: ['left', 'right'], text: 'Side of a positive distance to an object, sign, light or point of the free space: left or right' },
  { name: 'option.objects_speed', key: 'objects_ground', words: ['relative', 'ground'], text: 'Speed of objects: relative to the own car, or over ground' },
  { name: 'option.objects_distance_to', key: 'objects_center', words: ['side', 'center'], text: 'Distances to the closest side of the object, or to its center. The reference_point says it better, if there is one' },
  { name: 'option.lanes_positive', key: 'lanes_right', words: ['left', 'right'], text: 'Side of a positive distance to a line: left or right' },
]
export const NEW_SENSOR: SensorOptions = { x: 3.65, y: 0, z: 0.2, yaw: 0, objects_right: false, objects_ground: false, objects_center: false, lanes_right: false }
/** A sensor with this name, where such a one usually is: front_radar, rear_left_radar. Nobody has measured it, so it is only to start with. */
export function newSensor(name: string): SensorOptions {
  const words = new Set(name.split('_'))
  const has = (...some: string[]) => some.some((x) => words.has(x))
  const [rear, front] = [has('rear', 'back', 'rl', 'rr'), has('front', 'fl', 'fr')]
  const side = (has('left', 'fl', 'rl') ? 1 : 0) - (has('right', 'fr', 'rr') ? 1 : 0)
  const camera = has('camera', 'cam')
  if (camera && !side) return { ...NEW_SENSOR, ...(rear ? { x: -0.9, z: 0.6, yaw: 180 } : { x: 1.9, z: 0.9 }) }
  if (!side) return rear ? { ...NEW_SENSOR, x: -0.9, yaw: 180 } : NEW_SENSOR
  const [x, yaw] = rear ? [-0.8, 130] : front ? [3.4, 50] : [2, 90]
  return { ...NEW_SENSOR, x, y: 0.8 * side, z: camera ? 0.7 : 0.2, yaw: yaw * side }
}
export const MOST_SENSORS = 20
/** Names that would be mixed up with something else. */
const TAKEN = new Set([...KIND_NAMES.map((x) => kindOf(x).word), 'lane_boundary', 'mounting_position', 'option', 'constructor'])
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
  const used = new Set(Object.keys(signals).filter((key) => isAround(key) && !isFunction(key)).map((key) => splitKey(key).sensor))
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
  const own = /(?:obj|object|target|tgt|track|trk|sign|light|point|space)[a-z]*[ _]?(\d{1,3})/i.exec(chosen.signal.name)
  return new Map([[own ? String(Number(own[1])) : '', chosen]])
}

/** object.3.distance_x of a sensor. n is empty for things that have no number, or that are all sent in one message. */
export const keyFor = (kind: KindName, n: string, value: string, sensor = '') => `${inFront(sensor)}${kind}.${n && `${n}.`}${value}`
/** The parts of such a key. */
export function readKey(key: string): { sensor: string; kind: KindName; n: string; value: string } {
  const { sensor, rest } = splitKey(key)
  const parts = rest.split('.')
  return { sensor, kind: parts[0] as KindName, n: parts.length === 3 ? parts[1]! : '', value: parts.at(-1)! }
}
const NUMBERS = new WeakMap<Record<string, string>, Map<string, Map<string, string>>>()
/** The signals of the objects of a sensor, by their number: object.3.distance_x is in '3'. There can be thousands, so they are only sorted once. */
export function numbersOf(signals: Record<string, string>, kind: KindName, value: string, sensor = ''): Map<string, string> {
  let all = NUMBERS.get(signals)
  if (!all) {
    all = new Map()
    for (const key of Object.keys(signals).filter((x) => isAround(x) && !isFunction(x)).sort((a, b) => Number(readKey(a).n) - Number(readKey(b).n))) {
      const one = readKey(key)
      const name = keyFor(one.kind, '', one.value, one.sensor)
      const list = all.get(name)
      if (list) list.set(one.n, signals[key]!)
      else all.set(name, new Map([[one.n, signals[key]!]]))
    }
    NUMBERS.set(signals, all)
  }
  return all.get(keyFor(kind, '', value, sensor)) ?? new Map()
}
/** Whether all objects are sent in the same message, one after the other. */
export const isListed = (signals: Record<string, string>, kind: KindName, sensor = '') =>
  kindOf(kind).how === 'numbered' && Object.keys(valuesOf(kind)).some((value) => numbersOf(signals, kind, value, sensor).has(''))
/** Everything besides the own car: around it, and its functions. */
export const isAround = (key: string) => key.includes('.')
export const isFunction = (key: string) => key.startsWith('function.')

const sameValues = (a: Adjust | undefined, b: Adjust | undefined) => JSON.stringify(Object.entries(a?.values ?? {}).sort()) === JSON.stringify(Object.entries(b?.values ?? {}).sort())
/** The inputs that are changed together with this one: the same value of all objects of a sensor, or of its lines, if nothing says that they are different. */
export function withLikeIt({ signals, adjust }: Pick<Draft, 'signals' | 'adjust'>, key: string): string[] {
  if (!isAround(key)) return [key]
  const { sensor, kind, n, value } = readKey(key)
  if (kindOf(kind).how === 'single') return [key]
  // The states of two functions have different numbers. The warnings to the left and to the right have the same.
  if (kind === 'function') return value.startsWith('warning_') ? ['warning_left', 'warning_right'].map((x) => keyFor(kind, n, x)).filter((x) => x === key || (x in signals && sameValues(adjust[x], adjust[key]))) : [key]
  const edge = (x: string) => x.startsWith('road_edge')
  const all = Object.keys(signals).filter((x) => isAround(x) && splitKey(x).sensor === sensor && readKey(x).kind === kind && readKey(x).value === value)
  return all.filter((x) => x === key || (sameValues(adjust[x], adjust[key]) && edge(readKey(x).n) === edge(n)))
}
/** The changes of all inputs after this one was changed. Lines can have other signs on the left and on the right, so only the meanings of their numbers are the same. */
export function adjusted(draft: Pick<Draft, 'signals' | 'adjust'>, key: string, to: Adjust): Draft['adjust'] {
  const all = { ...draft.adjust }
  const [from, sides] = [draft.adjust[key] ?? NO_ADJUST, isAround(key) && kindOf(readKey(key).kind).how === 'sides']
  for (const x of withLikeIt(draft, key)) {
    const own = all[x] ?? NO_ADJUST
    const alike = x === key || (!sides && own.factor === from.factor && own.offset === from.offset && own.unit === from.unit)
    const next = alike ? to : { ...own, values: to.values }
    if (isAdjusted(next)) all[x] = next
    else delete all[x]
  }
  return all
}

/** Without the signals of these inputs. */
export function without(draft: Draft, gone: (key: string) => boolean): Pick<Draft, 'signals' | 'adjust'> {
  const keep = <T,>(all: Record<string, T>) => Object.fromEntries(Object.entries(all).filter(([key]) => !gone(key)))
  return { signals: keep(draft.signals), adjust: keep(draft.adjust) }
}

/**
 * What was found by the names of the signals, next to what is chosen already. Of sensors with a name everything stays, because
 * nobody can guess them. Only what none of them tells is added, such as the traffic signs, and functions that have no signal yet. The state is always that of one sensor.
 */
export function withSuggestion(current: Draft, found: Pick<Draft, 'signals' | 'adjust'> & { options?: VehicleOptions; learned?: Record<string, number> }): Draft {
  const named = sensorsOf(current).some(Boolean)
  const about = (key: string) => { const { kind, n } = readKey(key); return kind === 'function' ? n : kind }
  const told = new Set(['health', ...Object.keys(current.signals).filter(isAround).map(about)])
  const mine = without(current, (key) => !named || !isAround(key))
  const theirs = without({ ...found, options: current.options }, (key) => named && isAround(key) && told.has(about(key)))
  // What its numbers mean is known together with a learned signal.
  const learned = new Set(Object.keys(theirs.signals).filter((key) => found.learned?.[key]).map((key) => key.split('.')[0]!))
  const names = [...learned].flatMap((kind) => MEANT[kind] ?? [])
  const meant = found.options ? Object.fromEntries(names.map((x) => [x, found.options![x]])) : {}
  return { signals: { ...theirs.signals, ...mine.signals }, adjust: { ...theirs.adjust, ...mine.adjust }, options: { ...current.options, ...meant } }
}
/** The same as OPTIONS in services/learned.py */
const MEANT: Record<string, (keyof VehicleOptions)[]> = {
  yaw_rate: ['yaw_right'], acceleration_y: ['acceleration_right'], steering: ['steering_right', 'ratio'],
  object: ['objects_right', 'objects_ground', 'objects_center', 'objects_from', 'objects_from_z'], lane: ['lanes_right', 'lanes_from'],
}

/** How a value is called in the file: sensor_data.front_radar.moving_object.3.base.position.x. The groups that are not from OSI only have sensor_data when there is a sensor. */
export function inputFor(kind: KindName, n: string, value: string, sensor = ''): string {
  const { word, own } = kindOf(kind)
  if (kind === 'function') return [HOST_DATA, word, FUNCTIONS[n as FunctionName].word, valuesOf(kind)[value]!.name].join('.')
  return [sensor || !own ? DATA : '', sensor, word, n, valuesOf(kind)[value]!.name].filter(Boolean).join('.')
}

const WORDS = [...new Set(SENSOR_KINDS.map((x) => kindOf(x).word))].join('|')
const SENSOR = new RegExp(`^sensor_data\\.([^.]+)\\.((?:${WORDS}|mounting_position|option)\\..+)$`)
const THING = new RegExp(`^(?:sensor_data\\.)?(${WORDS})(?:\\.(\\{n\\}|\\d{1,3}|${SIDE_NAMES.join('|')}))?\\.(.+)$`)
const DOES = new RegExp(`^${HOST_DATA}\\.${KINDS.function.word}\\.(\\w+)\\.(.+)$`)
/** The sensor whose name is in this input, and the rest of it. */
function sensorIn(input: string): { sensor: string; rest: string } {
  const [, sensor, rest] = SENSOR.exec(input) ?? []
  return sensor ? { sensor, rest: rest! } : { sensor: '', rest: input }
}

/** The key of an input: speed, object.{n}.distance_x, lane.left.offset. The names of earlier versions are known too. */
export function keyOf(input: string): string | null {
  const { sensor, rest } = sensorIn(input)
  if (sensor && !isSensorName(sensor)) return null
  const host = HOST.find((x) => x.input === input || x.old === input)
  if (host) return host.role
  const [, called, says] = DOES.exec(input) ?? []
  if (called) {
    const n = FUNCTION_NAMES.find((x) => FUNCTIONS[x].word === called) ?? ''
    const value = Object.entries(valuesOf('function', n)).find(([, x]) => x.name === says)?.[0]
    return n && value ? keyFor('function', n, value) : null
  }
  const [, old = '', name] = /^object(?:\.(\{n\}|\d{1,3}))?\.(\w+)$/.exec(rest) ?? []
  if (name) return Object.hasOwn(KINDS.object.values, name) ? keyFor('object', old, name, sensor) : null
  const [, word, n = '', last] = THING.exec(rest) ?? []
  const numbered = n === N || /^\d/.test(n)
  for (const kind of SENSOR_KINDS) {
    const { how, values, word: own } = kindOf(kind)
    if (own !== word) continue
    if (how === 'sides' ? !Object.hasOwn(SIDES, n) : how === 'single' ? n : n && !numbered) continue
    if (kind === 'point' && !n) continue // a point alone is no edge
    const value = Object.keys(values).find((v) => values[v]!.name === last)
    if (value) return keyFor(kind, n, value, sensor)
  }
  return null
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
  for (const n of FUNCTION_NAMES) for (const [value, { text }] of Object.entries(valuesOf('function', n))) {
    const { short, title, ...rest } = FUNCTIONS[n]
    rows.push(one(inputFor('function', n, value), keyFor('function', n, value), `${short}: ${value === 'state' ? `${title}. ` : ''}${text}${value === 'state' && 'own' in rest ? '. Not from OSI' : ''}`))
  }
  const note = 'Write it in the column "signal"'
  const optionRow = (name: string, o: Option | SensorOption, value: unknown) =>
    row(name, `${o.text}. ${note}`, 'words' in o ? o.words[value ? 1 : 0] : String(value), '', '', o.key === 'yaw' ? { factor: 1, offset: 0, unit: 'deg', values: {} } : undefined)
  const numbered = (kind: KindName, sensor: string) => {
    const listed = isListed(draft.signals, kind, sensor)
    for (const [value, { text }] of Object.entries(valuesOf(kind))) {
      const all = [...numbersOf(draft.signals, kind, value, sensor)].flatMap(([n, id]) => { const x = index.get(id); return x ? [[n, x] as const] : [] })
      const adjusts = new Set(all.map(([n]) => JSON.stringify(draft.adjust[keyFor(kind, n, value, sensor)] ?? null)))
      const pattern = all.length > 1 && all.every(([n]) => n) && adjusts.size === 1 && patternOf(all, groups)
      if (pattern) rows.push(row(inputFor(kind, N, value, sensor), text, pattern[0], pattern[1], all[0]![1].group.source, draft.adjust[keyFor(kind, all[0]![0], value, sensor)]))
      else if (all.length) rows.push(...all.map(([n]) => one(inputFor(kind, n, value, sensor), keyFor(kind, n, value, sensor), text)))
      else rows.push(row(inputFor(kind, listed ? '' : N, value, sensor), text))
    }
  }
  const seenBy = (sensor: string) => {
    for (const kind of SENSOR_KINDS) {
      const { how, title } = kindOf(kind)
      if (how === 'numbered') { numbered(kind, sensor); continue }
      for (const side of how === 'sides' ? SIDE_NAMES : ['']) for (const [value, { text }] of Object.entries(valuesOf(kind))) {
        const about = side ? SIDES[side as Side] : title
        rows.push(one(inputFor(kind, side, value, sensor), keyFor(kind, side, value, sensor), text.toLowerCase().includes(about.toLowerCase()) ? text : `${about}: ${text}`))
      }
    }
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
    const thing = isAround(name) && kindOf(readKey(name).kind).how === 'numbered' ? readKey(name) : null
    const [message, channel] = [cell('message'), cell('channel')]
    const many = thing?.n === N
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
      const key = thing ? keyFor(thing.kind, many ? n : thing.n && String(Number(thing.n)), thing.value, sensor) : name
      draft.signals[key] = x.signal.id
      if (adjusted) draft.adjust[key] = adjust
    }
    if (sensor) draft.options.sensors[sensor] ??= NEW_SENSOR
  })
  // A sensor without any signal does not exist. Its rows about the place can come before or after the signals.
  for (const sensor of Object.keys(draft.options.sensors)) draft.options.sensors[sensor] = { ...(mounting.get(sensor) ?? NEW_SENSOR) }
  return { draft, problems }
}
