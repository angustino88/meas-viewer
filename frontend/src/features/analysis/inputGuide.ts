import type { VehicleRole } from '../../api/types'
import { type FunctionName, FUNCTIONS, type KindName, SIDES, type Side, valuesOf } from './vehicleInputs'
import { kindOf, readKey, textOf } from './vehicleMap'

/**
 * What a user has to know to choose the right signal for an input: what it is, its unit, what it is used for, and how to tell
 * it from similar ones. What it is comes from the mapping file, so that both say the same.
 *
 * Units and what a signal without one is taken for are those of backend/app/api/v1/vehicle.py and processing/vocabulary.py.
 */
export interface Guide {
  what: string
  unit: string // in short, next to the name. '': it has none
  units: string // all that are possible, as a sentence
  use: string
  right?: string // how the right one looks in the graph
  wrong?: string // signals with similar names
  names?: string // usual ones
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
  return `The unit ${unit.trim()} does not fit. Possible: ${unitsOf(key, x[1])}. Is it the right signal?`
}

const READ: Record<Read, string> = {
  plain: 'It is shown as it is sent.',
  share: 'None or %. From 0 to 1, or from 0 to 100 %.',
  text: 'None. It is a state: each number has a meaning. The texts of the DBC file are used, and with the pencil you say what a number means.',
  flag: 'None. It is yes or no: 0 is no, and everything else is yes, unless the texts of the signal say something else.',
  there: 'None. It is yes or no: 0 is no, and everything else is yes, unless the texts of the signal say something else.',
  id: 'None. It is a number.',
  type: 'None. Each number is a type. The texts of the DBC file are used, and with the pencil you say what a number means.',
  age: 's or ms. Everything else is taken as a number of cycles of the sensor.',
}
const SWITCH = 'None. It is on or off: 0 is off, and everything else is on, unless the texts of the signal say something else.'

type More = Partial<Guide> & { use: string }
const RIGHT_LEFT = 'If it is the other way round,'
const wheel = (names: string): More => ({
  units: 'km/h, m/s, mph or kn. Turns are possible too, as rpm, rps, rad/s or °/s: then enter the **Wheel radius**. Without a unit, km/h is used.',
  use: 'The speed and the path of the car, more exact than from the speed signal. Wheels that slip or lock become red. Two wheels of an axle are needed, all four are best.',
  right: 'On a straight road all four are nearly the same, and close to the speed of the car. In a curve, the outer wheels are faster.',
  wrong: 'The direction of the wheel, a counter of its pulses, its torque, or a signal that only says whether the value is valid.', names,
})
const lamp = (use: string, names: string, more: Partial<Guide> = {}): More => ({ units: SWITCH, use, right: 'It changes at the moment when the lamp goes on or off.', wrong: 'A wish to switch it on (Request), a fault of the lamp, or the light sensor.', names, ...more })
const warns = (names: string, more: Partial<Guide> = {}): More => ({ units: SWITCH, use: 'Its lamp in the dashboard.', right: 'In a normal drive it is off the whole time. Many cars switch it on for a few seconds after the start.', wrong: 'A stored fault, a request, or the measured value itself.', names, ...more })
const door = (names: string, more: Partial<Guide> = {}): More => ({ units: SWITCH, use: 'It is open in the picture, and the dashboard names it.', right: 'It is off while the car drives.', wrong: 'The lock, the handle, the window, or the lamp in it.', names, ...more })

const ROLE: Record<VehicleRole, More> = {
  speed: {
    use: 'The path of the car, its label in the picture, and the dial in the dashboard. With two wheels of an axle, the speed is calculated from the wheels instead: **Speed from** changes that. A speed, two wheels of an axle or GPS is needed, everything else is optional.',
    right: 'It is 0 while the car stands, and changes smoothly. When there are several, take the one of the brake control unit (ESC). The one for the display is often a bit too high.',
    wrong: 'The set speed of the cruise control, a speed limit, the speed of one wheel, or the engine speed.', names: 'VehicleSpeed, VehSpd, v_Fzg, Fahrzeuggeschwindigkeit',
  },
  wheel_speed_fl: wheel('WheelSpeedFL, WhlSpd_FrLe, Radgeschw_VL'), wheel_speed_fr: wheel('WheelSpeedFR, WhlSpd_FrRi, Radgeschw_VR'),
  wheel_speed_rl: wheel('WheelSpeedRL, WhlSpd_ReLe, Radgeschw_HL'), wheel_speed_rr: wheel('WheelSpeedRR, WhlSpd_ReRi, Radgeschw_HR'),
  yaw_rate: {
    use: 'The curves of the path. It is the best signal for them.',
    right: `It is about 0 on a straight road and while the car stands. In a left curve it is positive. ${RIGHT_LEFT} change **Positive yaw rate**. At a crossing it is often 20 to 40 °/s.`,
    wrong: 'The yaw rate that the ESC wants (Target), its offset or error, or the yaw angle in °.', names: 'YawRate, VehYawRate, Gierrate, Giergeschwindigkeit',
  },
  acceleration_x: {
    use: 'The speed while all wheels slip or lock, for example in a hard stop. Without an engine speed or a power, the right dial of the dashboard shows it.',
    right: 'It is negative while the car brakes, about -10 m/s² in a full stop on a dry road, and about 0 at a steady speed.',
    wrong: 'The acceleration that ACC or AEB asks for, the position of the accelerator, or the one to the side.', names: 'LongitudinalAcceleration, LongAccel, ax, Laengsbeschleunigung',
  },
  acceleration_y: {
    use: 'The curves of the path when there is no yaw rate. With a yaw rate it only checks that both have the same positive side.',
    right: `It is about 0 on a straight road and positive in a left curve, usually less than 4 m/s². ${RIGHT_LEFT} change **Positive to the side**.`,
    wrong: 'The latitude of the GPS, which is often called Lat too, or the acceleration ahead.', names: 'LateralAcceleration, LatAccel, ay, Querbeschleunigung',
  },
  steering: {
    use: 'It turns the front wheels in the picture and the steering wheel in the dashboard. When there is no yaw rate, the path takes the curves from it.',
    right: `It is about 0 straight ahead, positive to the left, and several hundred degrees while parking. ${RIGHT_LEFT} change **Positive steering**. If it never gets larger than about 40°, it is the angle of the front wheels: then set **Steering ratio** to 1.`,
    wrong: 'The torque of the steering in Nm, its speed in °/s, or the angle that the lane keeping assist wants.', names: 'SteeringWheelAngle, StrWhlAng, Lenkradwinkel, LWS_Angle',
  },
  steering_speed: {
    use: 'It is shown in the list and in the large dashboard, to see how fast the driver steers.', right: 'It is 0 while the steering wheel is held still. In a fast evasive turn it is several hundred °/s.',
    wrong: 'The angle of the steering wheel in °, or the yaw rate of the car, which is in °/s too.', names: 'SteeringWheelSpeed, StrWhlAngSpd, LWS_Speed, Lenkradwinkelgeschwindigkeit',
  },
  brake: {
    units: 'None for a switch or a position: everything above 0 is pressed. With the unit of a pressure, such as bar, it is pressed above 2 bar.',
    use: '**BRAKE** in the dashboard, and the brake lights in the picture when there is no signal for **Brake light**.', right: 'It is on only while the driver brakes, just before the speed goes down.',
    wrong: 'The parking brake, a braking that a function asks for (Request), or the temperature of the brakes.', names: 'BrakePressed, BrakePedalSwitch, BrkPdl, Bremspedal',
  },
  brake_pressure: {
    use: 'The bar below **BRAKE** in the dashboard. Compared with the pressure from the pedal, it shows when the car brakes by itself.', right: 'It is about 0 without braking, 20 to 40 bar in a usual stop, and can be more than 100 bar in a hard one.',
    wrong: 'The pressure of a single wheel, the vacuum of the booster, or BrakePress without a unit, which can be a switch.', names: 'BrakePressure, BrkSysPrs, Bremsdruck',
  },
  pedal_pressure: {
    use: 'The white mark at the bar of the brake pressure: how hard the driver brakes.', right: 'It rises only when the driver presses the pedal, and stays about 0 while ACC or AEB brakes.',
    wrong: 'The pressure in the brakes, which rises also when the car brakes by itself.', names: 'MasterCylinderPressure, pMC, DriverBrakePressure, Hauptbremszylinderdruck',
  },
  gear: {
    units: READ.text, use: 'It tells when the car drives backwards, so that the path goes the right way. The dashboard shows it too.', right: 'It has only a few numbers, and one of them is reverse. Without texts, -1 is reverse. For another number, choose it with the pencil.',
    wrong: 'The gear that is wanted (Target), or the arrow that recommends another gear.', names: 'Gear, CurrentGear, GearLever, Gang, Fahrstufe',
  },
  latitude: { use: 'The path of the car and its direction to the north. Together with the speed and the yaw rate, it is the most exact path. The longitude is needed too.', right: 'It is a number with many decimals that changes slowly, between -90 and 90. In Germany it is 47 to 55.', wrong: 'Lat can also mean lateral, as in the acceleration to the side. Degrees and minutes in two signals cannot be used.', names: 'Latitude, GPS_Lat, Breitengrad' },
  longitude: { use: 'The path of the car, together with the latitude. Both are needed.', right: 'It is a number with many decimals that changes slowly, between -180 and 180. In Germany it is 6 to 15.', wrong: 'Long can also mean longitudinal, as in the acceleration ahead.', names: 'Longitude, GPS_Long, Laengengrad' },
  turn_signal: lamp('The turn signals in the picture and in the dashboard. It is for cars with one signal for both sides.', 'TurnSignal, TurnIndicator, BlinkerStatus', { units: READ.text, right: 'It has one number for left and one for right. Without texts, choose them with the pencil.', wrong: 'The lamp of one side: for that, there are **Left turn lamp** and **Right turn lamp**.' }),
  turn_left: lamp('The left turn signal in the picture and in the dashboard.', 'TurnSignalLeft, Blinker_li', { right: 'It goes on and off about 1.5 times in a second while the lamp flashes. If it stays on, it is the lever, which works too.' }),
  turn_right: lamp('The right turn signal in the picture and in the dashboard.', 'TurnSignalRight, Blinker_re', { right: 'It goes on and off about 1.5 times in a second while the lamp flashes. If it stays on, it is the lever, which works too.' }),
  hazard: lamp('Both turn signals at the same time.', 'HazardLights, HazardWarning, Warnblinker'), low_beam: lamp('The headlights in the picture.', 'LowBeam, HeadLamp, Abblendlicht'), high_beam: lamp('The far light in the picture, and its symbol in the dashboard.', 'HighBeam, MainBeam, Fernlicht', { wrong: 'Whether the high beam assist is switched on, or a wish to switch it on (Request).' }),
  fog_front: lamp('The front fog lights in the picture.', 'FogLightFront, Nebelscheinwerfer'), fog_rear: lamp('The rear fog light in the picture.', 'FogLightRear, Nebelschlussleuchte'),
  brake_light: lamp('The brake lights in the picture. They are taken from here first, and only then from the brake.', 'BrakeLight, StopLamp, Bremslicht', { wrong: 'The brake pedal: that belongs to **Brake**.' }),
  engine_speed: { use: 'The right dial of the dashboard, for a car with a combustion engine.', right: 'It is about 600 to 1,000 rpm while the engine idles, and 0 when it is off.', wrong: 'The wanted idle speed, the speed of the turbocharger, or of an electric motor.', names: 'EngineSpeed, EngRPM, Motordrehzahl, nMot' },
  power: { what: 'Power of the electric motor.', use: 'The right dial of the dashboard, for an electric car or a hybrid.', right: 'It is positive while the motor drives the car, and negative while braking charges the battery. If it is the other way round, set its **Factor** to -1 with the pencil.', wrong: 'The power of the battery, which often has the other sign, the largest possible power, or that of the charger.', names: 'MotorPower, EMotPwr, Antriebsleistung' },
  fuel_level: { what: 'How much fuel is in the tank.', units: '%. Without a unit, % is used. For litres, set the **Unit** to % and the **Factor** to 100 / size of the tank with the pencil.', use: 'The fuel in the dashboard.', right: 'It hardly changes in one drive.', wrong: 'The fuel that is used per hour or per 100 km.', names: 'FuelLevel, TankLevel, Tankinhalt' },
  battery_level: { use: 'The battery in the dashboard of an electric car.', right: 'It changes slowly, between 0 and 100 %.', wrong: 'The health of the battery (SOH), its voltage, or the level of the 12 V battery.', names: 'SOC, BatteryLevel, Ladezustand' },
  range: { use: 'The range in the dashboard.', right: 'It gets slowly smaller while driving.', wrong: 'The range of a radar or of a camera.', names: 'RemainingRange, DistanceToEmpty, Reichweite' },
  odometer: { use: 'The mileage in the dashboard.', right: 'It is a large number that only gets larger.', wrong: 'The way of this trip (Trip).', names: 'Odometer, Mileage, Kilometerstand' },
  outside_temperature: { use: 'The outside temperature in the dashboard.', right: 'It hardly changes while driving.', wrong: 'The temperature inside of the car, or of the air that the engine takes in.', names: 'OutsideTemp, AmbientTemp, Aussentemperatur' },
  coolant_temperature: { use: 'The temperature of the engine in the dashboard.', right: 'It rises after a cold start, and then stays at about 90 °C.', wrong: 'The temperature of the oil, or of the battery.', names: 'CoolantTemp, ECT, Kuehlmitteltemperatur' },
  battery_temperature: { use: 'The temperature of the battery in the dashboard of an electric car.', right: 'It is often 10 to 45 °C and changes slowly.', wrong: 'The temperature of a single cell, or of the 12 V battery.', names: 'BatteryTemp, HVBatTemp, Batterietemperatur' },
  ready: warns('VehicleReady, EVReady, Fahrbereit', { use: 'The green lamp in the dashboard of an electric car.', right: 'It is on during the whole drive.', wrong: 'Whether the car is locked, or whether it is charging.' }),
  check_engine: warns('CheckEngine, MIL, EngineWarning'), oil_pressure: warns('OilPressureWarning, OilPressureLow', { wrong: 'The oil pressure itself in bar.' }), coolant_hot: warns('CoolantWarning, EngineOverheat', { wrong: 'The coolant temperature itself in °C.' }),
  charging: warns('BatteryWarning, AlternatorWarning, Ladekontrolle', { wrong: 'Whether an electric car is charging, or the voltage of the battery.' }), brake_system: warns('BrakeWarning, BrakeFluidLow', { wrong: 'Whether the driver brakes: that belongs to **Brake**.' }),
  parking_brake: warns('ParkingBrake, EPB_Status, Handbremse', { right: 'It is on while the car is parked, and off while it drives.', wrong: 'The button of the parking brake, or the brake pedal.' }),
  abs: warns('ABSWarning, ABS_Lamp', { wrong: 'ABS_Active, which says that the ABS works at this moment. The lamp says that it has a fault.' }), esc: warns('ESCWarning, ESP_Lamp', { wrong: 'ESC_Active, which says that the ESC works at this moment.' }), airbag: warns('AirbagWarning, SRS_Lamp', { wrong: 'Whether an airbag has fired, or whether a seat is occupied.' }),
  seat_belt: warns('SeatBeltWarning, BeltUnfastened, Gurtwarnung', { right: 'It is on while the belt is open. If your signal is 1 when it is fastened, choose the meaning of its numbers with the pencil.', wrong: 'The tensioner of the belt, or whether somebody sits there.' }),
  tyre_pressure: warns('TyrePressureWarning, TPMS_Lamp', { wrong: 'The pressure of a tyre itself in bar.' }), fuel_low: warns('LowFuelWarning, FuelReserve', { wrong: 'The level of the fuel itself.' }),
  door_open: door('DoorOpen, AnyDoorOpen, TuerOffen', { use: 'The lamp for the doors in the dashboard, in a car that has only one signal for all doors.' }),
  door_fl: door('DoorFL_Open, DriverDoor, Tuer_VL'), door_fr: door('DoorFR_Open, PassengerDoor, Tuer_VR'), door_rl: door('DoorRL_Open, Tuer_HL'), door_rr: door('DoorRR_Open, Tuer_HR'), trunk: door('TrunkOpen, Tailgate, Heckklappe'), hood: door('HoodOpen, BonnetOpen, Motorhaube'),
  power_limited: warns('PowerLimited, LimpHome, Turtle'), ev_system: warns('EVSystemWarning, HV_Fault'),
}

const NOTE = 'A note in the list, and a hollow mark of the sensor on the car: what it sees cannot be trusted then.'
const SIGHT = 'See **Positive side** below when left and right are mixed up.'
const LINE = (c: string) => `The number ${c} of cameras that describe a line as y = c0 + c1 x + c2 x² + c3 x³.`
const PLACE = { right: 'It changes smoothly while the same thing is seen.', wrong: 'The error of the value (Std, RMS), a wanted distance, or the same value of another sensor.' }
/** Those that need more than their text. What is not here is only shown. */
const VALUE: { [K in KindName]?: Record<string, Partial<Guide>> } = {
  object: {
    distance_x: { ...PLACE, use: 'The place of the object in the picture. Both distances are needed, or no object is shown.', right: 'It is positive ahead of the sensor, and gets smaller while the car comes closer. Radars see up to about 250 m.', names: 'Obj01_DistX, Obj_dx, LongDist, Abstand_x' },
    distance_y: { ...PLACE, use: 'The place of the object in the picture. Both distances are needed, or no object is shown.', right: `It is about 0 for a car in the same lane, and 3 to 4 m for one in the next lane. ${SIGHT}`, names: 'Obj01_DistY, Obj_dy, LatDist, Abstand_y' },
    distance_z: { use: 'How high it is drawn in 3D, for example a bridge above the road. Without it, everything stands on the road.', right: 'It is about 0 for a car, and several metres for a bridge.', names: 'Obj01_DistZ, Obj_Height_Pos' },
    speed_x: { use: 'The speed of the object, whether it stands, its arrow and its text.', right: 'Most radars send it relative to the own car: a parked car then has the own speed with a minus. If parked cars have 0, choose **over ground** for **Speed** below.', wrong: 'The speed of the own car, or the acceleration of the object.', names: 'Obj01_VrelX, Obj_vx, RelSpeed' },
    speed_y: { use: 'It tells an object that crosses from one that stands.', right: `It is about 0 for a car that drives ahead. ${SIGHT}`, names: 'Obj01_VrelY, Obj_vy' },
    type: { use: 'The shape in the picture: car, truck, bicycle or person. Without it, a plain block is drawn.', right: 'It has only a few numbers, and does not change while the same thing is seen.', wrong: 'How sure the sensor is about the type: that is **Type is right**.', names: 'Obj01_Class, ObjType, Classification' },
    valid: { what: 'Whether there is an object now.', use: 'It says whether this place in the list has an object now. Without it, both distances at 0 mean that there is none.', right: 'It is on only while the distances have sensible values.', names: 'Obj01_Valid, Obj_Flag' },
    id: { what: 'The number that the sensor gives to an object while it sees it.', use: 'It tells when another object takes the same place in the list. When all objects are in one message, one after the other, it is needed.', right: 'It stays the same while one object is seen, and jumps for the next one.', wrong: 'The number in the name of the signal, as 01 in Obj01, or a message counter.', names: 'Obj01_ID, TrackID' },
    existence: { use: 'An object with 0 is not shown. Other values are in the list.', names: 'Obj01_ExistProb, ProbOfExist' },
    length: { use: 'The size in the picture. Without it, a usual size for the type is drawn.', right: 'It is about 4 to 5 m for a car.', names: 'Obj01_Length' }, width: { use: 'The size in the picture. Without it, a usual size for the type is drawn.', right: 'It is about 1.8 m for a car, and 2.5 m for a truck.', names: 'Obj01_Width' },
    height: { use: 'The size in 3D. Without it, a usual height for the type is drawn.', right: 'It is about 1.5 m for a car.', names: 'Obj01_Height' },
    heading: { use: 'How the object is turned in the picture.', right: 'It is about 0 for a car that drives in the same direction, and about 3.14 rad or 180° for one that comes towards you.', wrong: 'The angle at which the sensor sees the object (Azimuth), or how fast it turns.', names: 'Obj01_Heading, Obj_Orientation, YawAngle' },
    point: { use: 'Where the box lies around the measured point. Without it, the choice **Distance** below is used.', right: 'Its numbers differ from sensor to sensor, so nothing is used until they have a text or a meaning.', names: 'Obj01_RefPoint' },
    state: { use: 'An object that is only predicted is dashed, and pale in 3D.', right: 'Its numbers differ from sensor to sensor, so nothing is used until they have a text or a meaning.', names: 'Obj01_MeasState, Predicted' },
    selected: { use: 'The object that a function follows has a bold frame.', right: 'It is on for at most a few objects.', names: 'Obj01_Selected' },
    ttc: { use: 'It is in the list, and at an object that you click.', right: 'It gets smaller while the car comes closer. A large number such as 25.5 often means that there is none: enter it with the pencil as an invalid number.', names: 'Obj01_TTC, TimeToCollision' },
    rcs: { units: 'dBsm. The number is shown as it is sent.', use: 'It is in the list when you click the object. It says how well the radar sees it.', right: 'It is often 5 to 20 for a car, and less than 0 for a pedestrian.', names: 'Obj01_RCS' },
  },
  lane: {
    offset: { use: 'The place of the line in the picture. This one or c0 is needed for each line.', right: `It is about 1 to 2 m for the lines of the own lane. ${SIGHT}`, wrong: 'The width of the lane, or the distance of the car to the middle of the lane.', names: 'LaneLeft_Dist, LnMkr_Le_Offset, LeftLine_C0' },
    angle: { use: 'The direction of the line in the picture.', right: 'It is close to 0, and changes when the car changes the lane.', names: 'LaneLeft_Heading, LnMkr_Le_Angle' },
    curvature: { use: 'The bend of the line in the picture.', right: 'It is close to 0: a curve with a radius of 500 m has 0.002 1/m. If the line in the picture bends only half as much as the road, the signal is c2: then choose it for c2.', wrong: 'The radius of the curve in m.', names: 'LaneLeft_Curv' },
    curvature_change: { use: 'How the bend changes farther away.', right: 'It is a very small number.', names: 'LaneLeft_CurvRate' },
    c0: { what: LINE('c0'), use: 'The place of the line, for cameras that send c0 to c3. This one or **Distance (c0)** is needed.', right: `It is about 1 to 2 m for the lines of the own lane. ${SIGHT}`, names: 'LeftLine_C0, LH_Position' },
    c1: { what: LINE('c1'), units: 'None, or rad. It is the slope of the line, and for such small angles both are the same.', use: 'The direction of the line, for cameras that send c0 to c3.', right: 'It is close to 0.', names: 'LeftLine_C1' }, c2: { what: LINE('c2'), use: 'The bend of the line, for cameras that send c0 to c3. It is half of the curvature.', right: 'It is very close to 0.', names: 'LeftLine_C2' }, c3: { what: LINE('c3'), use: 'How the bend changes, for cameras that send c0 to c3.', right: 'It is a very small number.', names: 'LeftLine_C3' },
    range: { use: 'How far the line is drawn.', right: 'It is often 30 to 100 m.', names: 'LaneLeft_ViewRange' }, range_start: { use: 'Where the line begins in the picture.' }, valid: { use: 'A line is only drawn while this is on.', names: 'LaneLeft_Valid' },
    type: { use: 'It tells dashed lines from solid ones, and a curb from a guard rail.', names: 'LaneLeft_Type' }, color: { what: 'The color of the line. For example: 1 is white, 2 is yellow.' }, quality: { what: 'How good the camera sees the line, as a state such as low or high.' }, confidence: { what: 'How sure the camera is that this is a line, 0 to 1 or in %.' },
  },
  sign: {
    distance_x: { ...PLACE, use: 'The place of the sign in the picture. Without both distances, the sign is only in the list.', names: 'Sign1_DistX' }, distance_y: { ...PLACE, use: 'The place of the sign in the picture. Without both distances, the sign is only in the list.', right: `It is a few metres to the side. ${SIGHT}`, names: 'Sign1_DistY' },
    distance_z: { use: 'How high the sign hangs in 3D. Without it, 2.2 m.', names: 'Sign1_DistZ' }, type: { use: 'Which sign is drawn. One that is not known is gray, with its text in the list.', names: 'Sign1_Type, TSR_SignClass' },
    value: { units: 'km/h or mph. It is shown with the unit of the signal.', use: 'The number on the sign, such as 80.', wrong: 'The speed limit for the car now: that is **Speed limit** below.', names: 'Sign1_Value, TSR_Speed' }, country: { what: 'The country whose signs the camera expects.' }, valid: { what: 'Whether there is a sign now.', use: 'A sign is only shown while this is on.', names: 'Sign1_Valid' }, id: { use: 'It tells one sign from the next. When all signs are in one message, one after the other, it is needed.', what: 'The number that the camera gives to a sign.', names: 'Sign1_ID' }, existence: { use: 'A sign with 0 is not shown.' },
  },
  light: {
    distance_x: { ...PLACE, use: 'The place of the traffic light in the picture. Without both distances, it is only in the list.', names: 'TrafficLight1_DistX' }, distance_y: { ...PLACE, use: 'The place of the traffic light in the picture. Without both distances, it is only in the list.', right: `It is a few metres to the side. ${SIGHT}`, names: 'TrafficLight1_DistY' },
    distance_z: { use: 'How high the light hangs in 3D. Without it, 2.9 m.', names: 'TrafficLight1_DistZ' }, color: { use: 'The lamp that is on in the picture.', right: 'Its numbers differ from camera to camera, so nothing is used until they have a text or a meaning.', names: 'TrafficLight1_Color' },
    valid: { what: 'Whether there is a traffic light now.', use: 'A traffic light is only shown while this is on.', names: 'TrafficLight1_Valid' }, id: { what: 'The number that the camera gives to a traffic light.', use: 'It tells one light from the next. When all lights are in one message, one after the other, it is needed.', names: 'TrafficLight1_ID' }, existence: { use: 'A traffic light with 0 is not shown.' },
  },
  point: { x: { use: 'The light area in front of the sensor. Both parts of each point are needed.', names: 'FreeSpace1_X' }, y: { use: 'The light area in front of the sensor. Both parts of each point are needed.', right: SIGHT, names: 'FreeSpace1_Y' } },
  space: { valid: { use: 'The free space is only drawn while this is on.', names: 'FreeSpace_Valid' } },
  limit: {
    value: { units: 'km/h or mph. Without a unit, km/h is used.', use: 'The speed limit in the list, and the sign and the red mark in the dashboard.', right: 'It has steps such as 30, 50 and 80. A number such as 255 often means that there is none: say so with the pencil.', wrong: 'The value of a sign that is seen, or the set speed of the cruise control.', names: 'SpeedLimit, TSR_SpeedLimit, ISA_Limit' },
    valid: { what: 'Whether the speed limit is known.', use: 'The speed limit is only shown while this is on.', names: 'SpeedLimit_Valid' }, source: { what: 'Where the speed limit comes from. For example: 1 is camera, 2 is map.' }, confidence: { what: 'How sure the car is about the speed limit, 0 to 1 or in %.' },
  },
  health: {
    status: { use: 'It is in the list, below the sensor.', names: 'Radar_Status, SensorState' }, blind: { use: NOTE, names: 'Radar_Blind, Blockage' }, failed: { use: NOTE, names: 'Radar_Fault' }, hot: { use: NOTE }, misaligned: { use: NOTE }, misaligned_up: { use: NOTE }, starting: { use: NOTE }, dropped: { use: NOTE },
    count: { units: 'None. It is a number.', use: 'It is compared with the number of objects that arrive.', names: 'NumObjects, ObjCount' },
  },
  function: {
    state: { use: 'What the function does, in the list **Functions of the car** and for most functions as a symbol in the dashboard. It is the most important signal, together with the warning.', right: 'It changes when the driver switches the function on or off, and when it starts to work.', wrong: 'A setting in the menu of the car, or the state of the sensor.' },
    warning: { use: 'It lights up at the car in the picture and in the dashboard. For ACC and PDC it is only written. It is the most important signal, together with the state.', right: 'It is 0 nearly the whole time.', wrong: 'Whether the warning is switched on in the menu.' },
    warning_left: { use: 'It lights up at the left side of the car in the picture and in the dashboard.', right: 'It is 0 nearly the whole time.' }, warning_right: { use: 'It lights up at the right side of the car in the picture and in the dashboard.', right: 'It is 0 nearly the whole time.' },
    acceleration: { use: 'It is in the list when you click the function.', right: 'It is negative while the function wants to brake.', wrong: 'The measured acceleration of the car.' }, set_speed: { use: 'The set speed of ACC in the dashboard and in the list.', right: 'It stays the same for a long time, in steps of 1, 5 or 10.', wrong: 'The speed of the car, or the speed limit.' },
    time_gap: { units: 's. Without a unit it is a level, such as 1 to 5.', use: 'The bars and the time gap in the dashboard.', right: 'It changes only when the driver changes it.', wrong: 'The time gap that the car has now, which changes all the time.' },
    distance: { use: 'The distance to the car ahead in the dashboard.', right: 'It gets smaller while the car comes closer.', wrong: 'The distance that the driver has set.' }, ttc: { use: 'It is in the list when you click the function.', right: 'It gets smaller while the car comes closer to something.' },
  },
}
const SHOWN: Record<KindName, string> = {
  object: 'It is in the list when you click the object. The picture does not need it.', lane: 'It is in the list when you click the line. The picture does not need it.', sign: 'It is in the list when you click the sign. The picture does not need it.', light: 'It is in the list when you click the traffic light. The picture does not need it.',
  point: 'The light area in front of the sensor.', space: 'It is in the list, below **Free space**.', limit: 'It is in the list, below the speed limit.', road: 'It is in the list. The picture does not need it.', health: 'It is in the list, below the sensor.', function: 'It is in the list when you click the function.',
}

/** The text of the mapping file, without what is only for that file. */
export const onScreen = (text: string) => `${text.replace(/\.? Not from OSI.*$/, '').replace(/([Vv])alues: (?=[-\d])/g, (_, v: string, at: number, all: string) => (v === 'V' && /(^|\. )$/.test(all.slice(0, at)) ? 'For example: ' : 'for example: '))
  .replace(/(-?\d+)=/g, '$1 is ').replaceAll('|', ', ').replace('write how long one is in the column "factor", such as 0.05, and s as the unit', 'enter with the pencil how long one is as the **Factor**, such as 0.05, and s as the **Unit**').replace('How high it hangs is position.z', 'How high it hangs is **Height above sensor**').replace(/\.$/, '')}.`

/** Everything about an input, by its key: `speed`, or `front_radar/object.3.distance_x`. */
/** Words of the interface are between ** and **. */
export function guideOf(key: string): Guide {
  const meaning = meaningOf(key)
  const [short, units] = isMeasured(meaning) ? [pretty(meaning[1]), `${unitsOf(key, meaning[1])}. Without a unit, ${pretty(meaning[1])} is used.`] : ['', meaning ? READ[meaning] : '']
  if (!key.includes('.')) return { what: onScreen(textOf(key as VehicleRole)), unit: short, units, ...ROLE[key as VehicleRole] }
  const { kind, n, value } = readKey(key)
  const { text } = valuesOf(kind, n)[value]!
  const about = kind === 'function' ? `${FUNCTIONS[n as FunctionName].title}. ` : kindOf(kind).how === 'sides' ? `${SIDES[n as Side]}. ` : ''
  const more: Partial<Guide> = VALUE[kind]?.[value] ?? {}
  return { unit: short, units, use: SHOWN[kind], ...more, what: about + (more.what ?? onScreen(text)) }
}
