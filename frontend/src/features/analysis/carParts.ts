import type { Group, SignalInfo, VehicleRole } from '../../api/types'
import { signalsOf } from '../workspace/compare'
import { type Draft, ROLES } from './vehicle'
import { FUNCTIONS, type FunctionName, type KindName, valuesOf } from './vehicleInputs'
import { optionsOf, readKey } from './vehicleMap'

type Place = [number, number, number]
/**
 * The parts of the car: how each is called, and where it goes when the car is taken apart, in m ahead, to the left and up.
 * A file with another car has these names for its nodes, see “The car as a file” in README.md.
 */
export const CAR_PARTS = {
  body: { label: 'Roof, sides and fenders', away: [0, 0, 1.9] }, structure: { label: 'Body structure', away: [0, 0, 0] }, cabin: { label: 'Interior trim', away: [0, 0, 0.95] }, windshield: { label: 'Windshield and rear window', away: [0, 0, 2.35] },
  bumper_front: { label: 'Front bumper', away: [1.5, 0, 0] }, bumper_rear: { label: 'Rear bumper', away: [-1.3, 0, 0] }, hood: { label: 'Hood', away: [0.7, 0, 1.45] }, trunk: { label: 'Trunk lid', away: [-1, 0, 1] },
  door_fl: { label: 'Door, front left', away: [0.1, 1.45, 0] }, door_fr: { label: 'Door, front right', away: [0.1, -1.45, 0] }, door_rl: { label: 'Door, rear left', away: [-0.15, 1.45, 0] }, door_rr: { label: 'Door, rear right', away: [-0.15, -1.45, 0] },
  mirror_l: { label: 'Mirror, left', away: [0.15, 1.45, 0.25] }, mirror_r: { label: 'Mirror, right', away: [0.15, -1.45, 0.25] },
  headlight_l: { label: 'Headlight, left', away: [1.25, 0.35, 0.25] }, headlight_r: { label: 'Headlight, right', away: [1.25, -0.35, 0.25] }, taillight_l: { label: 'Rear light, left', away: [-1.15, 0.3, 0.3] }, taillight_r: { label: 'Rear light, right', away: [-1.15, -0.3, 0.3] },
  engine: { label: 'Engine', away: [0.45, 0, 0.75] }, alternator: { label: 'Alternator', away: [0.85, -0.35, 0.75] }, gearbox: { label: 'Transmission', away: [0.3, 0.55, 0.55] }, mounts: { label: 'Engine mounts', away: [0.45, 0, 0.3] }, cooling: { label: 'Radiator and fan', away: [1, 0, 0.1] },
  battery12: { label: '12 V battery', away: [0.25, 0.75, 1] }, motor: { label: 'Electric motor', away: [-0.5, 0, -0.45] }, hv_battery: { label: 'High voltage battery', away: [0, 0, -0.65] }, tank: { label: 'Fuel tank', away: [0, 0, -0.65] }, exhaust: { label: 'Exhaust', away: [0, 0, -0.45] }, subframe: { label: 'Subframe', away: [0, 0, -0.4] },
  brake_unit: { label: 'Brake booster', away: [0, 0.3, 1.05] }, pedals: { label: 'Brake pedal', away: [0, 0.1, 1.35] }, accelerator: { label: 'Accelerator pedal', away: [0, 0, 1.35] }, parkbrake: { label: 'Parking brake pedal', away: [0, 0.2, 1.35] },
  steering: { label: 'Steering', away: [0, 0, 1.15] }, cluster: { label: 'Instrument cluster', away: [-0.05, 0, 1.4] }, dash: { label: 'Dashboard and console', away: [0, 0, 1] }, seat_fl: { label: 'Driver seat', away: [0, 0, 0.95] }, seat_fr: { label: 'Passenger seat', away: [0, 0, 0.95] }, seat_rear: { label: 'Rear seats', away: [-0.1, 0, 0.95] },
  radar: { label: 'Front radar', away: [1.15, 0, 0] }, camera: { label: 'Front camera', away: [0, 0, 1.65] }, uss_front: { label: 'Parking sensors, front', away: [1.72, 0, 0] }, uss_rear: { label: 'Parking sensors, rear', away: [-1.42, 0, 0] },
  corner_fl: { label: 'Corner radar, front left', away: [1.3, 0.3, 0] }, corner_fr: { label: 'Corner radar, front right', away: [1.3, -0.3, 0] }, corner_rl: { label: 'Corner radar, rear left', away: [-1, 0.3, 0] }, corner_rr: { label: 'Corner radar, rear right', away: [-1, -0.3, 0] },
  adas: { label: 'Driver assistance unit', away: [-0.25, 0, 0.5] }, esp: { label: 'ABS and ESP unit', away: [0, -0.55, 0.75] }, gps: { label: 'Antenna', away: [0, 0, 2.2] },
  wheel_fl: { label: 'Wheel, front left', away: [0.25, 1, -0.1] }, wheel_fr: { label: 'Wheel, front right', away: [0.25, -1, -0.1] }, wheel_rl: { label: 'Wheel, rear left', away: [-0.25, 1, -0.1] }, wheel_rr: { label: 'Wheel, rear right', away: [-0.25, -1, -0.1] },
  brake_fl: { label: 'Brake, front left', away: [0.25, 0.58, -0.1] }, brake_fr: { label: 'Brake, front right', away: [0.25, -0.58, -0.1] }, brake_rl: { label: 'Brake, rear left', away: [-0.25, 0.58, -0.1] }, brake_rr: { label: 'Brake, rear right', away: [-0.25, -0.58, -0.1] },
  susp_fl: { label: 'Suspension, front left', away: [0.25, 0.3, -0.1] }, susp_fr: { label: 'Suspension, front right', away: [0.25, -0.3, -0.1] }, susp_rl: { label: 'Suspension, rear left', away: [-0.25, 0.3, -0.1] }, susp_rr: { label: 'Suspension, rear right', away: [-0.25, -0.3, -0.1] },
} satisfies Record<string, { label: string; away: Place }>
export type PartId = keyof typeof CAR_PARTS
export const PART_IDS = Object.keys(CAR_PARTS) as PartId[]

const WHEELS: PartId[] = ['wheel_fl', 'wheel_fr', 'wheel_rl', 'wheel_rr']
const BRAKES: PartId[] = ['brake_fl', 'brake_fr', 'brake_rl', 'brake_rr']
const DOORS: PartId[] = ['door_fl', 'door_fr', 'door_rl', 'door_rr']
const LIGHTS: PartId[] = ['headlight_l', 'taillight_l', 'headlight_r', 'taillight_r']

/** The part that each signal of the own car is about. [] is the whole car. */
const OF_CAR: Record<VehicleRole, PartId[]> = {
  speed: [], yaw_rate: [], acceleration_x: [], acceleration_y: [], latitude: ['gps'], longitude: ['gps'],
  wheel_speed_fl: ['wheel_fl'], wheel_speed_fr: ['wheel_fr'], wheel_speed_rl: ['wheel_rl'], wheel_speed_rr: ['wheel_rr'], tyre_pressure: WHEELS,
  steering: ['steering'], steering_speed: ['steering'], gear: ['gearbox'], brake: ['pedals'], pedal_pressure: ['pedals', 'brake_unit'], brake_pressure: ['brake_unit', ...BRAKES],
  brake_system: ['brake_unit', ...BRAKES], parking_brake: ['parkbrake', 'brake_rl', 'brake_rr'], abs: ['esp', ...BRAKES], esc: ['esp', ...BRAKES],
  turn_signal: LIGHTS, hazard: LIGHTS, turn_left: ['headlight_l', 'taillight_l'], turn_right: ['headlight_r', 'taillight_r'], low_beam: ['headlight_l', 'headlight_r'], high_beam: ['headlight_l', 'headlight_r'], fog_front: ['bumper_front'], fog_rear: ['taillight_l', 'taillight_r'], brake_light: ['taillight_l', 'taillight_r'],
  engine_speed: ['engine'], check_engine: ['engine'], oil_pressure: ['engine'], coolant_temperature: ['cooling'], coolant_hot: ['cooling'], fuel_level: ['tank'], fuel_low: ['tank'], charging: ['battery12', 'alternator'],
  power: ['motor'], power_limited: ['motor'], ready: ['motor'], battery_level: ['hv_battery'], battery_temperature: ['hv_battery'], ev_system: ['hv_battery', 'motor'],
  odometer: ['cluster'], range: ['cluster'], outside_temperature: ['cluster'], airbag: ['steering', 'dash'], seat_belt: ['seat_fl', 'seat_fr'],
  door_open: DOORS, door_fl: ['door_fl'], door_fr: ['door_fr'], door_rl: ['door_rl'], door_rr: ['door_rr'], trunk: ['trunk'], hood: ['hood'],
}
/** The sensors that such a function normally uses. No recording says it, and a car can have others. */
const OF_FUNCTION: Record<FunctionName, PartId[]> = {
  acc: ['radar'], fcw: ['radar', 'camera'], aeb: ['radar', 'camera'], aes: ['radar', 'camera'], eba: ['esp'], ldw: ['camera'], lka: ['camera'],
  bsw: ['corner_rl', 'corner_rr'], lca: ['corner_rl', 'corner_rr'], rcta: ['corner_rl', 'corner_rr'], rcw: ['corner_rl', 'corner_rr'], dow: ['corner_rl', 'corner_rr'], pdc: ['uss_front', 'uss_rear'], rear_aeb: ['uss_rear'],
}
const SEEN_BY_CAMERA = new Set<KindName>(['lane', 'sign', 'light', 'point', 'space', 'limit', 'road'])

/** CrRL_Obj1 → cr, rl, obj */
const wordsOf = (text: string) => new Set(text.split(/[^A-Za-z]+|(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/).map((x) => x.toLowerCase()))
const has = (words: Set<string>, ...some: string[]) => some.some((x) => words.has(x))

const SENSOR_WORDS = ['camera', 'cam', 'radar', 'cr', 'lidar', 'uss', 'ultrasonic', 'parking', 'pdc']
/** Which sensor this is, from how it or its message is called. null: the car has no such part. */
function sensorPart(words: Set<string>, kind: KindName, at: { x: number; y: number; yaw: number } | null): PartId[] | null {
  const code = (['fl', 'fr', 'rl', 'rr'] as const).find((x) => words.has(x))
  let [rear, side] = [has(words, 'rear', 'back') || !!code?.startsWith('r'), (has(words, 'left') || code?.endsWith('l') ? 1 : 0) - (has(words, 'right') || code?.endsWith('r') ? 1 : 0)]
  const camera = has(words, 'camera', 'cam')
  if (at) { // what the name does not say
    if (!rear && !has(words, 'front') && !code) rear = Math.abs(at.yaw) > 90
    side ||= Math.abs(at.y) > 0.4 ? Math.sign(at.y) : 0
  }
  if (has(words, 'uss', 'ultrasonic', 'parking', 'pdc')) return [rear ? 'uss_rear' : 'uss_front']
  if (camera || (SEEN_BY_CAMERA.has(kind) && !has(words, 'radar'))) return rear || side ? null : ['camera']
  if (side) return [`corner_${rear ? 'r' : 'f'}${side > 0 ? 'l' : 'r'}`]
  return rear ? ['corner_rl', 'corner_rr'] : has(words, 'lidar') ? null : ['radar']
}

/** The parts that an input of the mapping is about. [] is the whole car, and null a part that the car does not have. */
export function partsOfInput(key: string, message: string, name: string, options: Draft['options']): PartId[] | null {
  if (!key.includes('.')) return OF_CAR[key as VehicleRole] ?? []
  const { sensor, kind, n, value } = readKey(key)
  if (kind === 'function') {
    const all = OF_FUNCTION[n as FunctionName] ?? []
    const side = value === 'warning_left' ? 'l' : value === 'warning_right' ? 'r' : ''
    return ['adas', ...all.filter((x) => !side || !x.startsWith('corner_') || x.endsWith(side))]
  }
  if (!sensor && SEEN_BY_CAMERA.has(kind)) return ['camera'] // "left" is then a side of the road
  // The name of a signal can be about the object, so it only helps when that of the message says nothing.
  const words = wordsOf(sensor || message)
  return sensorPart(sensor || has(words, ...SENSOR_WORDS) ? words : wordsOf(`${message}_${name}`), kind, sensor && options.sensors[sensor] ? optionsOf(options, sensor) : null)
}

function aboutInput(key: string): string {
  if (!key.includes('.')) return ROLES.find((x) => x.role === key)?.label ?? ''
  const { sensor, kind, n, value } = readKey(key)
  const label = valuesOf(kind)[value]?.label ?? ''
  return kind === 'function' ? `${FUNCTIONS[n as FunctionName]?.short ?? n}: ${label}` : [sensor, [kind, n].filter(Boolean).join(' ').replace('_', ' '), label].filter(Boolean).join(', ')
}

/** One signal of the mapping, and the parts that it is about. null: this car does not have them. */
export interface PartRow { signal: SignalInfo; group: Group; about: string; parts: PartId[] | null }

/** The own car first, then its functions, then what the sensors see: that can be thousands of signals. */
const placeOf = (key: string) => (OF_CAR[key as VehicleRole] ? 0 : key.startsWith('function.') ? 1 : 2)
/** All chosen signals by message, in the order of the recording. `there`: the parts that the shown car has. */
export function partRows({ signals, options }: Pick<Draft, 'signals' | 'options'>, groups: Group[], there: ReadonlySet<string>): PartRow[] {
  const byId = signalsOf(groups)
  const found = new Map<string, { about: string[]; parts: PartId[]; whole: boolean; place: number }>()
  for (const [key, id] of Object.entries(signals)) {
    const known = byId.get(id)
    if (!known) continue // after another DBC file was attached
    const parts = partsOfInput(key, known.group.name, known.signal.name, options)
    const row = found.get(id) ?? { about: [], parts: [], whole: false, place: 2 }
    row.place = Math.min(row.place, placeOf(key))
    row.about.push(aboutInput(key))
    row.whole ||= parts?.length === 0
    for (const x of parts ?? []) if (there.has(x) && !row.parts.includes(x)) row.parts.push(x)
    found.set(id, row)
  }
  const first = (group: Group) => Math.min(...group.signals.map((x) => found.get(x.id)?.place ?? 3))
  const sorted = groups.map((group) => ({ group, place: first(group) })).sort((a, b) => a.place - b.place)
  return sorted.flatMap(({ group }) => group.signals.flatMap((signal) => {
    const row = found.get(signal.id)
    return row ? [{ signal, group, about: row.about.join('\n'), parts: row.parts.length || row.whole ? row.parts : null }] : []
  }))
}

const TOGETHER: [PartId[], string][] = [[WHEELS, 'All four wheels'], [DOORS, 'All four doors'], [BRAKES, 'All four brakes'], [['headlight_l', 'headlight_r'], 'Headlights'], [['taillight_l', 'taillight_r'], 'Rear lights'], [['uss_front', 'uss_rear'], 'Parking sensors'], [['corner_rl', 'corner_rr'], 'Rear corner radars']]
export const NOT_THERE = 'Not in this car'
/** How parts are called together. */
export function partNames(parts: PartId[] | null): string {
  if (!parts) return NOT_THERE
  if (!parts.length) return 'Whole car'
  let rest = parts
  const names: string[] = []
  for (const [group, name] of TOGETHER) if (group.every((x) => rest.includes(x))) { names.push(name); rest = rest.filter((x) => !group.includes(x)) }
  names.push(...rest.map((x) => CAR_PARTS[x].label))
  return names.length > 3 ? `${parts.length} parts` : names.join(', ')
}

/** What was chosen: a signal by its ID, a message by the ID of its group, or a part that was clicked. */
export interface Chosen { kind: 'signal' | 'message' | 'part'; id: string }
export function partsOfChosen(chosen: Chosen | null, rows: PartRow[], there: ReadonlySet<string>): PartId[] {
  if (!chosen) return []
  if (chosen.kind === 'part') return there.has(chosen.id) ? [chosen.id as PartId] : []
  return [...new Set(rows.filter((x) => (chosen.kind === 'signal' ? x.signal.id : x.group.id) === chosen.id).flatMap((x) => x.parts ?? []))]
}

/** Those whose name, message, meaning or part has all of these words. */
export function findRows(rows: PartRow[], text: string): PartRow[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  return words.length ? rows.filter((x) => { const all = [x.signal.name, x.group.name, x.about, partNames(x.parts), ...(x.parts ?? []).map((p) => CAR_PARTS[p].label)].join('\n').toLowerCase(); return words.every((w) => all.includes(w)) }) : rows
}
