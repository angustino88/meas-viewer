import type { VehicleRole } from '../../api/types'
import { type FunctionName, FUNCTIONS, type KindName, SIDES, type Side } from './vehicleInputs'
import { kindOf, readKey } from './vehicleMap'

/**
 * The specification of each input: what the signal has to be, and nothing about any other signal. A signal that fits to it is
 * the right one.
 *
 * Units, what a signal without one is taken for, and the values of states are those of the backend: api/v1/vehicle.py,
 * processing/vocabulary.py and processing/meanings.py. The usual ranges are typical ones for a car. Nothing is checked against them.
 */
export interface Spec {
  what: string
  unit: string // in short, next to the name. '': it has none
  units: string // all that are possible, as a sentence
  range?: string // of what is measured
  positive?: string // the direction in which it gets larger
  zero?: string
  values?: string // of a state
  use: string
}

/** The units of each quantity as in backend/app/processing/units.py. The first spelling is the usual one. */
export const QUANTITIES = {
  speed: ['m/s', 'km/h kmh kph kmph', 'mph mi/h', 'kn knots'],
  angle: ['rad', 'deg degree degrees grad'],
  'turn rate': ['rad/s', 'deg/s degree/s degrees/s deg/sec grad/s'],
  curvature: ['1/m m-1 m^-1 rad/m', '1/km'],
  'curvature change': ['1/m2 1/m^2 m-2 m^-2 1/m/m'],
  acceleration: ['m/s2 m/s/s m/s^2', 'g'],
  rotation: ['rpm 1/min u/min min-1 r/min rev/min', 'rps rev/s'],
  temperature: ['degC C celsius', 'degF F fahrenheit', 'K kelvin'],
  pressure: ['Pa', 'hPa mbar', 'kPa', 'MPa', 'bar', 'psi'],
  length: ['m', 'km', 'cm', 'mm', 'mi mile miles', 'ft', 'in inch'],
  time: ['s sec', 'ms msec', 'us', 'min', 'h'],
  power: ['W watt', 'kW', 'PS', 'hp'],
  share: ['% percent'],
}
type Quantity = keyof typeof QUANTITIES
/** What is measured, and what a signal without a unit is taken for. */
type Measured = readonly [Quantity, string]
/** Not measured: how its numbers are read. */
type Read = 'plain' | 'share' | 'text' | 'flag' | 'there' | 'id' | 'type' | 'age'

const [M, V, A, RAD, CURVE, CHANGE, S] = [['length', 'm'], ['speed', 'm/s'], ['acceleration', 'm/s2'], ['angle', 'rad'], ['curvature', '1/m'], ['curvature change', '1/m2'], ['time', 's']] as const satisfies Measured[]
const FOUND = { id: 'id', valid: 'there', existence: 'share', confidence: 'share', distance_x: M, distance_y: M, distance_z: M } as const
const CAR: Partial<Record<VehicleRole, Measured>> = {
  speed: ['speed', 'km/h'], wheel_speed_fl: ['speed', 'km/h'], wheel_speed_fr: ['speed', 'km/h'], wheel_speed_rl: ['speed', 'km/h'], wheel_speed_rr: ['speed', 'km/h'],
  yaw_rate: ['turn rate', 'deg/s'], acceleration_x: A, acceleration_y: A, steering: ['angle', 'deg'], latitude: ['angle', 'deg'], longitude: ['angle', 'deg'],
  engine_speed: ['rotation', 'rpm'], power: ['power', 'kW'], coolant_temperature: ['temperature', 'degC'], battery_temperature: ['temperature', 'degC'], outside_temperature: ['temperature', 'degC'],
  fuel_level: ['share', '%'], battery_level: ['share', '%'], range: ['length', 'km'], odometer: ['length', 'km'], brake_pressure: ['pressure', 'bar'], pedal_pressure: ['pressure', 'bar'], steering_speed: ['turn rate', 'deg/s'],
}
const VALUES: Record<KindName, Record<string, Measured | Read>> = {
  object: {
    ...FOUND, speed_x: V, speed_y: V, acceleration_x: A, acceleration_y: A, yaw_rate: ['turn rate', 'rad/s'], length: M, width: M, height: M, heading: RAD, type: 'type', obstacle: 'share', state: 'text', movement: 'text', direction: 'text',
    point: 'text', age: 'age', rcs: 'plain', ttc: S, ttm: S, zone: 'text', lane: 'text', occlusion: 'text', selected: 'flag', distance_x_error: M, distance_y_error: M, speed_x_error: V, speed_y_error: V, acceleration_x_error: A, acceleration_y_error: A,
  },
  lane: {
    offset: M, angle: RAD, curvature: CURVE, curvature_change: CHANGE, c0: M, c1: 'plain', c2: CURVE, c3: CHANGE, range_start: M, range: M, valid: 'there', confidence: 'share', type: 'text', color: 'text', marking_width: M, lane_width: M,
    quality: 'text', crossing: 'flag', departure: 'text', tlc: S, id: 'plain',
  },
  sign: { ...FOUND, type: 'text', value: 'text', unit: 'text', width: M, height: M, more: 'text', lane: 'text', country: 'text', passed: 'flag' },
  light: { ...FOUND, color: 'text', flashing: 'flag', arrow: 'text', type: 'text', height: M, lane: 'text', relevant: 'flag' },
  point: { x: M, y: M },
  space: { valid: 'there', confidence: 'share' },
  road: { width: M, curvature: CURVE, heading: RAD },
  limit: { value: 'text', valid: 'there', source: 'text', confidence: 'share' },
  health: {
    status: 'text', objects: 'text', lanes: 'text', count: 'plain', failed: 'flag', blind: 'flag', hot: 'flag', starting: 'flag', dropped: 'flag', misaligned: 'flag', misaligned_up: 'flag', yaw: ['angle', 'deg'], pitch: ['angle', 'deg'],
  },
  function: {
    state: 'text', active: 'flag', enabled: 'flag', failed: 'flag', override: 'flag', warning: 'text', warning_left: 'text', warning_right: 'text', acceleration: A, set_speed: ['speed', 'km/h'], time_gap: 'text', distance: M, ttc: S,
  },
}

/** How it is read. null: a role of the car that is not measured, such as a lamp or the gear. */
export function meaningOf(key: string): Measured | Read | null {
  if (!key.includes('.')) return CAR[key as VehicleRole] ?? null
  const { kind, value } = readKey(key)
  return VALUES[kind][value] ?? null
}
const isMeasured = (x: ReturnType<typeof meaningOf>): x is Measured => Array.isArray(x)
const isWheel = (key: string) => key.startsWith('wheel_speed_')
/** What it can be sent in. Wheels also as turns. */
const quantitiesOf = (key: string): Quantity[] => { const x = meaningOf(key); return !isMeasured(x) ? [] : isWheel(key) ? ['speed', 'rotation', 'turn rate'] : [x[0]] }

const pretty = (unit: string) => unit.replace(/^deg(?=$|\/|C|F)/, '°').replace(/^us$/, 'µs').replace(/2$/, '²')
const listed = (all: string[]) => (all.length > 1 ? `${all.slice(0, -1).join(', ')} or ${all.at(-1)}` : all[0]!)
const unitsOf = (key: string, first: string) => {
  const all = quantitiesOf(key).flatMap((q) => QUANTITIES[q].map((x) => x.split(' ')[0]!))
  return listed([first, ...all.filter((x) => x !== first)].map(pretty))
}

const plain = (unit: string) => unit.replace(/\s+/g, '').replace(/^[[\]]+|[[\]]+$/g, '').replace('²', '2').replace('·', '*').replace('°', 'deg').replace(/[µμ]/, 'u')
const without = (unit: string) => ['', '-', '1', '[-]'].includes(unit.trim())
/** Says it when a signal with this unit cannot be used here, as a torque for an angle. Not when it only looks unusual. */
export function unitProblem(key: string, unit: string): string | null {
  const [x, all] = [meaningOf(key), quantitiesOf(key)]
  if (!isMeasured(x) || without(unit)) return null
  const mine = plain(unit).toLowerCase()
  if (all.some((q) => QUANTITIES[q].some((names) => names.toLowerCase().split(' ').includes(mine)))) return null
  return `The unit ${unit.trim()} does not fit. This input needs ${unitsOf(key, x[1])}.`
}

const READ: Record<Read, string> = {
  plain: 'None.', share: 'None or %.', text: 'None.', flag: 'None.', there: 'None.', id: 'None.', type: 'None.',
  age: 's or ms. A signal with no unit is a number of cycles of the sensor.',
}

/** The states that are understood, as in `_CHOICES` of backend/app/processing/meanings.py, without `invalid`. */
export const STATES: Record<string, string[]> = {
  gear: ['reverse', 'forward', 'neutral', 'park'], brake: ['pressed', 'released'], turn_signal: ['left', 'right', 'hazard', 'off'],
  'object.type': ['car', 'truck', 'motorcycle', 'bicycle', 'pedestrian', 'other'], 'object.state': ['measured', 'predicted'],
  'object.point': ['rear', 'rear left', 'left', 'front left', 'front', 'front right', 'right', 'rear right', 'center'],
  'object.movement': ['moving', 'stopped', 'stationary'], 'object.direction': ['oncoming', 'same', 'crossing'],
  'lane.type': ['solid', 'dashed'], 'lane.color': ['white', 'yellow', 'blue'],
  'sign.type': ['speed limit', 'end of speed limit', 'stop', 'give way', 'no overtaking', 'no entry', 'prohibition', 'warning', 'pedestrian crossing', 'priority road'], 'sign.unit': ['km/h', 'mph'],
  'light.color': ['off', 'red', 'yellow', 'green', 'red yellow'], 'light.arrow': ['left', 'straight on', 'right'],
  'limit.source': ['camera', 'map'], 'health.status': ['init', 'ok', 'reduced', 'fault'],
  'function.state': ['off', 'unavailable', 'standby', 'not active', 'active', 'override', 'fault'],
  'function.warning': ['no warning', 'warning', 'strong warning', 'warning left', 'warning right'],
  'function.warning_left': ['no warning', 'warning', 'strong warning'], 'function.warning_right': ['no warning', 'warning', 'strong warning'],
}
const EDGES = ['curb', 'guard rail', 'grass']
const TEXTS = 'The texts come from the DBC file or from the pencil.'
/** What a number means that has no text. */
const ALONE: Record<string, string> = {
  gear: 'Without texts, -1, -2 and -3 are reverse.', brake: 'Without texts, 0 is released, and a number above 0 is pressed. A pressure above 2 bar is pressed.',
  ...Object.fromEntries(['', '_left', '_right'].map((x) => [`function.warning${x}`, 'Without texts, 0 is no warning, and a number above 0 is a warning.'])),
}
/** Those whose meaning changes the picture. The others are only shown. */
const NEEDED = new Set(['turn_signal', 'object.type', 'object.state', 'object.point', 'lane.type', 'sign.type', 'light.color', 'function.state'])
function valuesText(key: string): string | undefined {
  const [meaning, own] = [meaningOf(key), key.includes('.')]
  const { kind, n, value } = own ? readKey(key) : { kind: '', n: '', value: '' }
  const about = own ? `${kind}.${value}` : key
  const states = about === 'lane.type' && n.startsWith('road_edge') ? EDGES : STATES[about]
  if (states) return `${listed(states).replace(/^./, (x) => x.toUpperCase())}. ${ALONE[about] ?? (NEEDED.has(about) ? 'Each number needs its text.' : 'A number that has no text is shown as the number.')} ${TEXTS}`
  if (!own && !meaning) return `On or off. Without texts, 0 is off, and a number above 0 is on. ${TEXTS}`
  if (meaning === 'flag' || meaning === 'there') return `Yes or no. Without texts, 0 is no, and a number above 0 is yes. ${TEXTS}`
  if (meaning === 'share') return '0 to 1, or 0 to 100 %.'
  if (meaning === 'text') return `Every state is shown with its text, or as its number. ${TEXTS}`
  return undefined
}

type Part = Partial<Spec> & { what: string; use: string }
const measured = (what: string, range: string, positive: string, zero: string, use: string): Part => ({ what, range, positive, zero, use })
/** What is never less than 0. */
const amount = (what: string, range: string, use: string, zero?: string): Part => ({ what, range, use, zero })
const turned = (setting: string) => `To the left. For a signal that is positive to the right, set **${setting}** to **is to the right**.`
const wheel = (which: string): Part => ({
  what: `Speed of the ${which} wheel, as a speed or as its rotation.`,
  units: 'km/h, m/s, mph or kn. For the rotation rpm, rps, rad/s or °/s, together with the **Wheel radius**. Without a unit, km/h is used.',
  range: '0 to 250 km/h, or 0 to 2,200 rpm.', positive: 'Forwards. The sign is not used.', zero: 'The wheel does not turn.',
  use: 'The speed and the path of the car, and the wheel in the picture. Two wheels of an axle are needed, all four are best.',
})
const lamp = (what: string, use: string): Part => ({ what: `Whether ${what} on.`, use })
const LAMP = 'Its lamp in the dashboard.'
const warns = (what: string, use = LAMP): Part => ({ what, use })
const door = (what: string): Part => ({ what: `Whether the ${what} is open.`, values: `On or off: on is open, off is closed. Without texts, 0 is closed, and a number above 0 is open. ${TEXTS}`, use: 'It is open in the picture, and the dashboard names it.' })

const ROLE: Record<VehicleRole, Part> = {
  speed: measured('Speed of the car over the road, along its length.', '0 to 250 km/h.', 'Forwards.', 'The car stands.', 'The path of the car, its label in the picture, and the dial in the dashboard.'),
  wheel_speed_fl: wheel('front left'), wheel_speed_fr: wheel('front right'), wheel_speed_rl: wheel('rear left'), wheel_speed_rr: wheel('rear right'),
  yaw_rate: measured('How fast the car turns around its vertical axis.', '-100 to 100 °/s. In normal driving -40 to 40 °/s.', turned('Positive yaw rate'), 'The car drives straight ahead, or stands.', 'The curves of the path.'),
  acceleration_x: measured('Acceleration of the car along its length.', '-12 to 12 m/s².', 'The car gets faster. While it brakes, the value is negative.', 'The speed stays the same.', 'The speed while all wheels slip or lock, and the right dial of the dashboard if there is no other value for it.'),
  acceleration_y: measured('Acceleration of the car to the side.', '-12 to 12 m/s². In normal driving -4 to 4 m/s².', `${turned('Positive to the side')} In a left curve it is to the left.`, 'The car drives straight ahead, or stands.', 'The curves of the path, if nothing else tells them.'),
  steering: measured('How far the steering wheel is turned.', '-540 to 540 °. In some cars up to 780 °.', turned('Positive steering'), 'Straight ahead.', 'The front wheels in the picture, the steering wheel in the dashboard, and the curves of the path, if nothing else tells them.'),
  steering_speed: measured('How fast the steering wheel is turned.', '-1,000 to 1,000 °/s.', 'To the left. A signal that has no sign can be used too.', 'The steering wheel is held still.', 'The list and the large dashboard: how fast the driver steers.'),
  brake: { what: 'Whether the driver presses the brake pedal.', units: 'None for a switch or a position. For a pressure bar, Pa, hPa, kPa, MPa or psi.', use: '**BRAKE** in the dashboard, and the brake lights in the picture, if they have no signal.' },
  brake_pressure: amount('Hydraulic pressure in the brakes of the car.', '0 to 200 bar. In a usual stop 20 to 40 bar.', 'The bar below **BRAKE** in the dashboard.', 'The car does not brake.'),
  pedal_pressure: amount('Brake pressure that the driver makes with the pedal.', '0 to 200 bar.', 'The white mark at the bar of the brake pressure in the dashboard: how hard the driver brakes.', 'The pedal is not pressed.'),
  gear: { what: 'Gear in which the car is.', use: 'It tells when the car drives backwards, so that the path goes the right way. The dashboard shows it too.' },
  latitude: measured('Geographic latitude of the car, as one number in degrees with decimals.', '-90 to 90 °.', 'North.', 'The equator.', 'The path of the car and its direction to the north. Latitude and longitude are needed together.'),
  longitude: measured('Geographic longitude of the car, as one number in degrees with decimals.', '-180 to 180 °.', 'East.', 'Greenwich.', 'The path of the car and its direction to the north. Latitude and longitude are needed together.'),
  turn_signal: { what: 'State of the turn signals, with both sides in one signal.', use: 'The turn signals in the picture and in the dashboard.' },
  turn_left: lamp('the left turn lamp is', 'The left turn signal in the picture and in the dashboard. It flashes there when the signal flashes.'), turn_right: lamp('the right turn lamp is', 'The right turn signal in the picture and in the dashboard. It flashes there when the signal flashes.'),
  hazard: lamp('the hazard lights are', 'Both turn signals in the picture and in the dashboard.'), low_beam: lamp('the low beam is', 'The headlights in the picture.'), high_beam: lamp('the high beam is', 'The far light in the picture, and its symbol in the dashboard.'),
  fog_front: lamp('the front fog lights are', 'The front fog lights in the picture.'), fog_rear: lamp('the rear fog light is', 'The rear fog light in the picture.'), brake_light: lamp('the brake lights are', 'The brake lights in the picture.'),
  engine_speed: amount('How fast the combustion engine turns.', '0 to 8,000 rpm. At idle 600 to 1,000 rpm.', 'The right dial of the dashboard.', 'The engine is off.'),
  power: measured('Power of the electric motor that drives the car.', '-150 to 300 kW.', 'The motor drives the car. While it charges the battery, the value is negative. For a signal the other way round, set its **Factor** to -1 with the pencil.', 'The motor does not drive and does not charge.', 'The right dial of the dashboard.'),
  fuel_level: { ...amount('How much fuel is in the tank, as a part of a full one.', '0 to 100 %.', 'The fuel in the dashboard.', 'The tank is empty.'), units: '%. Without a unit, % is used. For litres, set the **Unit** to % and the **Factor** to 100 / size of the tank with the pencil.' },
  battery_level: amount('State of charge of the high voltage battery.', '0 to 100 %.', 'The battery in the dashboard.', 'The battery is empty.'),
  range: amount('How far the car can still drive.', '0 to 1,000 km.', 'The range in the dashboard.'),
  odometer: amount('How far the car has driven since it was built.', '0 to 1,000,000 km.', 'The mileage in the dashboard.'),
  outside_temperature: amount('Temperature of the air outside.', '-40 to 50 °C.', 'The outside temperature in the dashboard.'), coolant_temperature: amount('Temperature of the coolant of the engine.', '-40 to 120 °C. In a warm engine about 90 °C.', 'The temperature of the engine in the dashboard.'),
  battery_temperature: amount('Temperature of the high voltage battery.', '-30 to 60 °C.', 'The temperature of the battery in the dashboard.'),
  ready: warns('Whether an electric car is ready to drive.', 'The green lamp in the dashboard.'),
  check_engine: warns('Whether the engine warning lamp (MIL) is on.'), oil_pressure: warns('Whether the oil pressure warning lamp is on.'), coolant_hot: warns('Whether the warning lamp of the coolant temperature is on.'),
  charging: warns('Whether the warning lamp of the 12 V battery is on.'), brake_system: warns('Whether the brake warning lamp is on.'), parking_brake: warns('Whether the parking brake is applied.'),
  abs: warns('Whether the ABS warning lamp is on.'), esc: warns('Whether the ESC warning lamp is on.'), airbag: warns('Whether the airbag warning lamp is on.'),
  seat_belt: { ...warns('Whether the seat belt warning lamp is on.'), values: `On or off: on is a belt that is not fastened. Without texts, 0 is off, and a number above 0 is on. ${TEXTS}` },
  tyre_pressure: warns('Whether the tyre pressure warning lamp is on.'), fuel_low: warns('Whether the low fuel warning lamp is on.'),
  door_open: { ...door('door'), what: 'Whether any door is open.', use: LAMP },
  door_fl: door('front left door'), door_fr: door('front right door'), door_rl: door('rear left door'), door_rr: door('rear right door'), trunk: door('trunk'), hood: door('hood over the engine'),
  power_limited: warns('Whether the power of an electric car is limited.'), ev_system: warns('Whether the warning lamp of the electric system is on.'),
}

const SIDE = turned('Positive side')
const [SENSOR, AHEAD] = ['The place of the sensor.', 'Ahead of the sensor.']
const LINE = (c: string, what: string) => `${what} It is ${c} in y = c0 + c1 x + c2 x² + c3 x³, where x is the distance ahead and y the distance to the side.`
const NOTE = 'A note in the list, and a hollow mark of the sensor on the car.'
const OVER = 'Relative to the own car or over ground, as set at **Speed** below.'
const spread = (what: string, range: string): Partial<Spec> & { what: string } => ({ what: `Standard deviation of the ${what}.`, range })
const sure = (what: string): Partial<Spec> & { what: string } => ({ what: `How sure the sensor is ${what}.` })
const placed = (what: string, high: string, use: string): Record<string, Part> => ({
  distance_x: measured(`Distance from the sensor to the ${what}, in the direction in which the sensor looks.`, '0 to 250 m.', AHEAD, SENSOR, `Its place in the picture. ${use}`),
  distance_y: measured(`Distance from the sensor to the ${what}, to the side.`, '-100 to 100 m.', SIDE, 'Straight ahead of the sensor.', `Its place in the picture. ${use}`),
  distance_z: measured(`Height of the middle of the ${what} above the sensor.`, '-2 to 10 m.', 'Up.', 'As high as the sensor.', `Its height in 3D. ${high}`),
})
const BOTH = 'It is only drawn with a distance ahead and a distance to the side.'
/** Those that need more than their text. */
const VALUE: Record<KindName, Record<string, Partial<Spec> & { what: string }>> = {
  object: {
    ...placed('object', 'Without it, the object stands on the road.', 'Each object needs a distance ahead and a distance to the side.'),
    speed_x: measured(`Speed of the object in the direction in which the sensor looks. ${OVER}`, '-70 to 70 m/s.', 'In the direction in which the sensor looks.', 'Relative: as fast as the own car. Over ground: it stands.', 'The arrow and the speed of the object, and whether it stands.'),
    speed_y: measured(`Speed of the object to the side. ${OVER}`, '-20 to 20 m/s.', SIDE, 'It does not move to the side.', 'The arrow and the speed of the object, and whether it crosses.'),
    acceleration_x: { what: 'Acceleration of the object in the direction in which the sensor looks.', range: '-12 to 12 m/s².', positive: 'Away from the sensor.' }, acceleration_y: { what: 'Acceleration of the object to the side.', range: '-12 to 12 m/s².', positive: SIDE },
    yaw_rate: { what: 'How fast the object turns around its vertical axis.', range: '-1 to 1 rad/s.', positive: SIDE, zero: 'It does not turn.' },
    type: { what: 'What kind of road user the object is.', use: 'The shape in the picture. Without it, a plain block is drawn.' },
    valid: { what: 'Whether there is an object now.', use: 'The object is only shown while this is yes.' }, id: { what: 'Number that the sensor gives to an object while it sees it. It stays the same for the same object.', use: 'It tells when another object takes the same place. It is needed when all objects are sent in one message, one after the other.' },
    existence: { ...sure('that the object exists'), use: 'An object with 0 is not shown.' }, confidence: sure('about the type'), obstacle: sure('that the car cannot drive over the object'),
    length: amount('Length of the object.', '0 to 20 m. A car has 4 to 5 m.', 'The size in the picture. Without it, a usual one for the type is drawn.'), width: amount('Width of the object.', '0 to 3 m. A car has about 1.8 m.', 'The size in the picture. Without it, a usual one for the type is drawn.'), height: amount('Height of the object, from its lower to its upper side.', '0 to 4 m. A car has about 1.5 m.', 'The size in 3D. Without it, a usual one for the type is drawn.'),
    heading: measured('Direction in which the object points.', '-3.14 to 3.14 rad, or -180 to 180 °.', SIDE, 'The direction in which the sensor looks.', 'How the object is turned in the picture.'),
    point: { what: 'Point of the object to which the distances are measured.', use: 'Where the box lies in the picture. Without it, **Distance** below is used.' }, state: { what: 'Whether the object is measured now or only predicted.', use: 'An object that is only predicted is dashed, and pale in 3D.' },
    movement: { what: 'Whether the object moves.' }, direction: { what: 'Way of the object compared with the own car.' }, age: { what: 'How long the sensor knows the object.', range: '0 s or more.' }, rcs: { what: 'Radar cross section: how strongly the object reflects the radar.', units: 'dBsm. The number is not converted.', range: '-20 to 40 dBsm. A car has 5 to 20 dBsm.' },
    ttc: { what: 'Time until the own car would hit the object, if both keep their speed.', range: '0 to 10 s.', zero: 'The collision.', use: 'The list, and the text at an object that you click.' }, ttm: { what: 'Time that is left for a maneuver to avoid the object.', range: '0 to 10 s.' },
    zone: { what: 'Zone of a function in which the object is, such as the blind spot.' }, lane: { what: 'Lane in which the object drives.' }, occlusion: { what: 'How much of the object is hidden.' }, selected: { what: 'Whether a function has chosen this object, for example to follow it.', use: 'The object has a bold frame.' },
    distance_x_error: spread('distance ahead', '0 to 5 m.'), distance_y_error: spread('distance to the side', '0 to 5 m.'), speed_x_error: spread('speed ahead', '0 to 5 m/s.'), speed_y_error: spread('speed to the side', '0 to 5 m/s.'), acceleration_x_error: spread('acceleration ahead', '0 to 5 m/s².'), acceleration_y_error: spread('acceleration to the side', '0 to 5 m/s².'),
  },
  lane: {
    offset: measured('Distance from the camera to the line, to the side.', '-10 to 10 m. The lines of the own lane are 1 to 2 m away.', SIDE, 'The line is at the camera.', 'The place of the line in the picture. Each line needs it, here or as c0.'),
    angle: measured('Angle between the line and the direction in which the camera looks.', '-0.2 to 0.2 rad.', SIDE, 'Both have the same direction.', 'The direction of the line in the picture.'),
    curvature: measured('Curvature of the line: 1 / radius of the curve.', '-0.02 to 0.02 1/m. A radius of 500 m is 0.002 1/m.', SIDE, 'The line is straight.', 'The bend of the line in the picture.'),
    curvature_change: measured('How much the curvature changes for each metre ahead.', '-0.001 to 0.001 1/m².', SIDE, 'The curvature stays the same.', 'How the bend of the line changes farther away.'),
    c0: measured(LINE('c0', 'Distance to the line at the camera, to the side.'), '-10 to 10 m. The lines of the own lane are 1 to 2 m away.', SIDE, 'The line is at the camera.', 'The place of the line in the picture. Each line needs it, here or as **Distance (c0)**.'),
    c1: { ...measured(LINE('c1', 'Slope of the line at the camera.'), '-0.2 to 0.2.', SIDE, 'The line has the direction in which the camera looks.', 'The direction of the line in the picture.'), units: 'None, or rad: for such small angles both are the same.' },
    c2: measured(LINE('c2', 'Half of the curvature at the camera.'), '-0.01 to 0.01 1/m.', SIDE, 'The line is straight.', 'The bend of the line in the picture.'), c3: measured(LINE('c3', 'A sixth of the change of the curvature.'), '-0.0002 to 0.0002 1/m².', SIDE, 'The curvature stays the same.', 'How the bend of the line changes farther away.'),
    range: amount('Distance ahead up to which the camera sees the line.', '0 to 100 m.', 'How far the line is drawn.'), range_start: amount('Distance ahead from which on the camera sees the line.', '0 to 30 m.', 'Where the line begins in the picture.'), valid: { what: 'Whether there is a line now.', use: 'The line is only drawn while this is yes.' },
    type: { what: 'Kind of the line, or of the edge of the road.', use: 'How the line is drawn.' }, color: { what: 'Color of the line.' }, confidence: { what: 'How sure the camera is that this is a line.' }, quality: { what: 'How well the camera sees the line, as a state.' },
    marking_width: { what: 'Width of the painted line.', range: '0.1 to 0.5 m.' }, lane_width: { what: 'Width of the lane.', range: '2.5 to 4 m.' }, crossing: { what: 'Whether the car drives over the line now.' }, departure: { what: 'Side to which the car leaves the lane.' }, tlc: { what: 'Time until the car crosses the line.', range: '0 to 10 s.', zero: 'The car is at the line.' }, id: { what: 'Number that the camera gives to the line.' },
  },
  sign: {
    ...placed('sign', 'Without it, 2.2 m above the road.', BOTH), type: { what: 'Which traffic sign it is.', use: 'The sign in the picture. One that is not known is gray, with its text in the list.' },
    value: { what: 'Number on the sign, such as the speed.', units: 'km/h or mph. It is shown with the unit of the signal.', range: '5 to 130 km/h.', values: 'The number itself, or a state whose text is the number.', use: 'The number on the sign in the picture.' }, unit: { what: 'Unit of the number on the sign.' },
    valid: { what: 'Whether there is a sign now.', use: 'The sign is only shown while this is yes.' }, id: { what: 'Number that the camera gives to a sign while it sees it.', use: 'It tells one sign from the next. It is needed when all signs are sent in one message, one after the other.' }, existence: { ...sure('that the sign exists'), use: 'A sign with 0 is not shown.' }, confidence: sure('about the type'),
    width: { what: 'Width of the sign.', range: '0.4 to 2 m.' }, height: { what: 'Height of the sign itself, from its lower to its upper side.', range: '0.4 to 2 m.' }, more: { what: 'Kind of the small sign below it.' }, lane: { what: 'Lane for which the sign is.' }, country: { what: 'Country whose signs the camera expects.' }, passed: { what: 'Whether the car is already behind the sign.' },
  },
  light: {
    ...placed('traffic light', 'Without it, 2.9 m above the road.', BOTH), color: { what: 'Lamp of the traffic light that is on.', use: 'The color in the picture.' }, type: { what: 'Kind of the traffic light, such as for cars or for pedestrians.' }, flashing: { what: 'Whether the lamp flashes.' }, arrow: { what: 'Arrow in the lamp.' },
    valid: { what: 'Whether there is a traffic light now.', use: 'The traffic light is only shown while this is yes.' }, id: { what: 'Number that the camera gives to a traffic light while it sees it.', use: 'It tells one light from the next. It is needed when all lights are sent in one message, one after the other.' }, existence: { ...sure('that the traffic light exists'), use: 'A traffic light with 0 is not shown.' }, confidence: sure('about the color'),
    height: { what: 'Height of the traffic light itself, from its lower to its upper side.', range: '0.5 to 1.5 m.' }, lane: { what: 'Lane for which the traffic light is.' }, relevant: { what: 'Whether the traffic light is the one for the own car.' },
  },
  point: {
    x: measured('Distance from the sensor to a point at the edge of the free space, ahead. The points are in the order of their numbers.', '0 to 100 m.', AHEAD, SENSOR, 'The light area in front of the sensor. Each point needs both of its distances.'),
    y: measured('Distance from the sensor to the same point, to the side.', '-50 to 50 m.', SIDE, 'Straight ahead of the sensor.', 'The light area in front of the sensor. Each point needs both of its distances.'),
  },
  space: { valid: { what: 'Whether the free space is known now.', use: 'The free space is only drawn while this is yes.' }, confidence: { what: 'How sure the sensor is about the free space.' } },
  limit: {
    value: { what: 'Speed limit that is valid for the car now.', units: 'km/h or mph. Without a unit, km/h is used.', range: '5 to 130 km/h.', values: 'The number itself, or a state whose text is the number.', use: 'The speed limit in the list, and the sign and the red mark in the dashboard.' },
    valid: { what: 'Whether the speed limit is known now.', use: 'The speed limit is only shown while this is yes.' }, source: { what: 'Where the speed limit comes from.' }, confidence: { what: 'How sure the car is about the speed limit.' },
  },
  road: { width: { what: 'Width of the road.', range: '3 to 30 m.' }, curvature: { what: 'Curvature of the road: 1 / radius of the curve.', range: '-0.02 to 0.02 1/m.', positive: SIDE, zero: 'The road is straight.' }, heading: { what: 'Angle between the road and the direction in which the sensor looks.', range: '-0.2 to 0.2 rad.', positive: SIDE, zero: 'Both have the same direction.' } },
  health: {
    status: { what: 'State of the sensor.' }, objects: { what: 'State of the list of objects of the sensor.' }, lanes: { what: 'State of the lane lines of the sensor.' }, count: { what: 'How many objects the sensor says that it sends.', values: 'A whole number, 0 or more.', use: 'It is compared with the number of objects that arrive.' },
    failed: { what: 'Whether the sensor has failed.', use: NOTE }, blind: { what: 'Whether the sensor is blind, for example because of dirt or snow.', use: NOTE }, hot: { what: 'Whether the sensor is too hot.', use: NOTE }, starting: { what: 'Whether the sensor is not ready yet.', use: NOTE }, dropped: { what: 'Whether the sensor sees more objects than it can send.', use: NOTE },
    misaligned: { what: 'Whether the sensor looks too far to the side.', use: NOTE }, misaligned_up: { what: 'Whether the sensor looks too far up or down.', use: NOTE }, yaw: { what: 'How far the sensor is turned to the side from where it should look.', range: '-5 to 5 °.', zero: 'It looks where it should.' }, pitch: { what: 'How far the sensor is tilted up or down from where it should look.', range: '-5 to 5 °.', zero: 'It looks where it should.' },
  },
  function: {
    state: { what: 'What the function does now.', use: 'The list **Functions of the car**, and for most functions a symbol in the dashboard.' }, active: { what: 'Whether the function controls the car now.' }, enabled: { what: 'Whether the driver has switched the function on.' }, failed: { what: 'Whether the function has a fault.' }, override: { what: 'Whether the driver overrides the function now, for example with the accelerator.' },
    warning: { what: 'Whether the function warns now.', use: 'It lights up at the car in the picture and in the dashboard. For ACC and PDC it is only written.' }, warning_left: { what: 'Whether the function warns now of something on the left.', use: 'It lights up at the left side of the car in the picture and in the dashboard.' }, warning_right: { what: 'Whether the function warns now of something on the right.', use: 'It lights up at the right side of the car in the picture and in the dashboard.' },
    acceleration: { what: 'Acceleration that the function asks for.', range: '-12 to 5 m/s².', positive: 'The car should get faster. A wish to brake is negative.', zero: 'The speed should stay the same.' }, set_speed: amount('Speed that the driver has set.', '0 to 250 km/h.', 'The set speed in the dashboard and in the list.'),
    time_gap: { what: 'Distance to the car ahead that the driver has set, as a time or as a level.', units: 's. A signal with no unit is a level.', range: '0.8 to 3 s, or level 1 to 5.', values: 'The number itself, or a state with its text.', use: 'The bars and the time gap in the dashboard.' }, distance: amount('Distance to the car ahead that the function follows.', '0 to 250 m.', 'The distance to the car ahead in the dashboard.'),
    ttc: { what: 'Time until the collision of which the function warns.', range: '0 to 10 s.', zero: 'The collision.' },
  },
}
const SHOWN: Record<KindName, string> = {
  object: 'The list, when you click the object.', lane: 'The list, when you click the line.', sign: 'The list, when you click the sign.', light: 'The list, when you click the traffic light.',
  point: 'The light area in front of the sensor.', space: 'The list, below **Free space**.', limit: 'The list, below the speed limit.', road: 'The list.', health: 'The list, below the sensor.', function: 'The list, when you click the function.',
}

/** Usual names, only for the search: Gierrate finds the yaw rate. They are not shown, because the name alone does not make a signal the right one. */
const NAMES: Record<string, string> = {
  speed: 'VehicleSpeed, VehSpd, v_Fzg, Fahrzeuggeschwindigkeit', wheel_speed_fl: 'WheelSpeedFL, WhlSpd_FrLe, Radgeschw_VL', wheel_speed_fr: 'WheelSpeedFR, WhlSpd_FrRi, Radgeschw_VR',
  wheel_speed_rl: 'WheelSpeedRL, WhlSpd_ReLe, Radgeschw_HL', wheel_speed_rr: 'WheelSpeedRR, WhlSpd_ReRi, Radgeschw_HR', yaw_rate: 'YawRate, VehYawRate, Gierrate, Giergeschwindigkeit',
  acceleration_x: 'LongitudinalAcceleration, LongAccel, ax, Laengsbeschleunigung', acceleration_y: 'LateralAcceleration, LatAccel, ay, Querbeschleunigung', steering: 'SteeringWheelAngle, StrWhlAng, Lenkradwinkel, LWS_Angle',
  steering_speed: 'SteeringWheelSpeed, StrWhlAngSpd, LWS_Speed, Lenkradwinkelgeschwindigkeit', brake: 'BrakePressed, BrakePedalSwitch, BrkPdl, Bremspedal', brake_pressure: 'BrakePressure, BrkSysPrs, Bremsdruck',
  pedal_pressure: 'MasterCylinderPressure, pMC, DriverBrakePressure, Hauptbremszylinderdruck', gear: 'Gear, CurrentGear, GearLever, Gang, Fahrstufe', latitude: 'Latitude, GPS_Lat, Breitengrad',
  longitude: 'Longitude, GPS_Long, Laengengrad', turn_signal: 'TurnSignal, TurnIndicator, BlinkerStatus', turn_left: 'TurnSignalLeft, Blinker_li', turn_right: 'TurnSignalRight, Blinker_re',
  hazard: 'HazardLights, HazardWarning, Warnblinker', low_beam: 'LowBeam, HeadLamp, Abblendlicht', high_beam: 'HighBeam, MainBeam, Fernlicht', fog_front: 'FogLightFront, Nebelscheinwerfer',
  fog_rear: 'FogLightRear, Nebelschlussleuchte', brake_light: 'BrakeLight, StopLamp, Bremslicht', engine_speed: 'EngineSpeed, EngRPM, Motordrehzahl, nMot', power: 'MotorPower, EMotPwr, Antriebsleistung',
  fuel_level: 'FuelLevel, TankLevel, Tankinhalt', battery_level: 'SOC, BatteryLevel, Ladezustand', range: 'RemainingRange, DistanceToEmpty, Reichweite', odometer: 'Odometer, Mileage, Kilometerstand',
  outside_temperature: 'OutsideTemp, AmbientTemp, Aussentemperatur', coolant_temperature: 'CoolantTemp, ECT, Kuehlmitteltemperatur', battery_temperature: 'BatteryTemp, HVBatTemp, Batterietemperatur',
  ready: 'VehicleReady, EVReady, Fahrbereit', check_engine: 'CheckEngine, MIL, EngineWarning', oil_pressure: 'OilPressureWarning, OilPressureLow', coolant_hot: 'CoolantWarning, EngineOverheat',
  charging: 'BatteryWarning, AlternatorWarning, Ladekontrolle', brake_system: 'BrakeWarning, BrakeFluidLow', parking_brake: 'ParkingBrake, EPB_Status, Handbremse', abs: 'ABSWarning, ABS_Lamp', esc: 'ESCWarning, ESP_Lamp',
  airbag: 'AirbagWarning, SRS_Lamp', seat_belt: 'SeatBeltWarning, BeltUnfastened, Gurtwarnung', tyre_pressure: 'TyrePressureWarning, TPMS_Lamp', fuel_low: 'LowFuelWarning, FuelReserve',
  door_open: 'DoorOpen, AnyDoorOpen, TuerOffen', door_fl: 'DoorFL_Open, DriverDoor, Tuer_VL', door_fr: 'DoorFR_Open, PassengerDoor, Tuer_VR', door_rl: 'DoorRL_Open, Tuer_HL', door_rr: 'DoorRR_Open, Tuer_HR',
  trunk: 'TrunkOpen, Tailgate, Heckklappe', hood: 'HoodOpen, BonnetOpen, Motorhaube', power_limited: 'PowerLimited, LimpHome, Turtle', ev_system: 'EVSystemWarning, HV_Fault',
  'object.distance_x': 'Obj01_DistX, Obj_dx, LongDist, Abstand_x', 'object.distance_z': 'Obj01_DistZ, Obj_Height_Pos', 'object.speed_x': 'Obj01_VrelX, Obj_vx, RelSpeed', 'object.type': 'Obj01_Class, ObjType, Classification',
  'object.valid': 'Obj01_Valid, Obj_Flag', 'object.id': 'Obj01_ID, TrackID', 'object.existence': 'Obj01_ExistProb, ProbOfExist', 'object.length': 'Obj01_Length', 'object.width': 'Obj01_Width', 'object.height': 'Obj01_Height',
  'object.heading': 'Obj01_Heading, Obj_Orientation, YawAngle', 'object.point': 'Obj01_RefPoint', 'object.state': 'Obj01_MeasState, Predicted', 'object.selected': 'Obj01_Selected', 'object.ttc': 'Obj01_TTC, TimeToCollision',
  'object.rcs': 'Obj01_RCS', 'lane.angle': 'LaneLeft_Heading, LnMkr_Le_Angle', 'lane.curvature': 'LaneLeft_Curv', 'lane.curvature_change': 'LaneLeft_CurvRate', 'lane.c1': 'LeftLine_C1', 'lane.c2': 'LeftLine_C2',
  'lane.c3': 'LeftLine_C3', 'lane.range': 'LaneLeft_ViewRange', 'lane.valid': 'LaneLeft_Valid', 'lane.type': 'LaneLeft_Type', 'sign.distance_x': 'Sign1_DistX', 'sign.distance_z': 'Sign1_DistZ',
  'sign.type': 'Sign1_Type, TSR_SignClass', 'sign.value': 'Sign1_Value, TSR_Speed', 'sign.valid': 'Sign1_Valid', 'sign.id': 'Sign1_ID', 'light.distance_x': 'TrafficLight1_DistX', 'light.distance_z': 'TrafficLight1_DistZ',
  'light.color': 'TrafficLight1_Color', 'light.valid': 'TrafficLight1_Valid', 'light.id': 'TrafficLight1_ID', 'point.y': 'FreeSpace1_Y', 'limit.value': 'SpeedLimit, TSR_SpeedLimit, ISA_Limit', 'limit.valid': 'SpeedLimit_Valid',
  'health.status': 'Radar_Status, SensorState', 'health.blind': 'Radar_Blind, Blockage', 'health.failed': 'Radar_Fault', 'health.count': 'NumObjects, ObjCount', 'point.x': 'FreeSpace1_X', 'space.valid': 'FreeSpace_Valid',
  'object.distance_y': 'Obj01_DistY, Obj_dy, LatDist, Abstand_y', 'object.speed_y': 'Obj01_VrelY, Obj_vy', 'lane.offset': 'LaneLeft_Dist, LnMkr_Le_Offset', 'lane.c0': 'LeftLine_C0, LH_Position', 'sign.distance_y': 'Sign1_DistY',
  'light.distance_y': 'TrafficLight1_DistY',
}
export const usualNames = (key: string) => (key.includes('.') ? NAMES[`${readKey(key).kind}.${readKey(key).value}`] : NAMES[key]) ?? ''

/** The specification of an input, by its key: `speed`, or `front_radar/object.3.distance_x`. Words of the interface are between ** and **. */
export function specOf(key: string): Spec {
  const [meaning, values] = [meaningOf(key), valuesText(key)]
  const [unit, units] = isMeasured(meaning) ? [pretty(meaning[1]), `${unitsOf(key, meaning[1])}. Without a unit, ${pretty(meaning[1])} is used.`] : ['', meaning ? READ[meaning] : 'None.']
  if (!key.includes('.')) return { unit, units, values, ...ROLE[key as VehicleRole] }
  const { kind, n, value } = readKey(key)
  const about = kind === 'function' ? `${FUNCTIONS[n as FunctionName].title}. ` : kindOf(kind).how === 'sides' ? `${SIDES[n as Side]}. ` : ''
  const own = VALUE[kind][value]!
  return { unit, units, values, use: SHOWN[kind], ...own, what: about + own.what }
}
