import { Group as Node, Mesh, MeshBasicMaterial, BoxGeometry } from 'three'
import { expect, it } from 'vitest'
import type { Group, VehicleOptions } from '../../api/types'
import { drivingCar, partsCar } from './carModel'
import { findRows, NOT_THERE, PART_IDS, partNames, partRows, partsOfChosen, partsOfInput } from './carParts'
import { look, openDoors } from './models3d'
import { simpleCar } from './simpleCar'
import { ROLES } from './vehicle'
import { FUNCTION_NAMES } from './vehicleInputs'

const options = { sensors: { left: { x: -0.8, y: 0.8, z: 0.2, yaw: 130 } } } as unknown as VehicleOptions
const parts = (key: string, message = '', name = '') => partsOfInput(key, message, name, options)
const group = (id: string, name: string, ...signals: string[]) => ({ id, name, kind: 'decoded', source: 'CAN 1', state: 'READY', signals: signals.map((x) => ({ id: x, name: x, unit: '', kind: 'numeric', value_table: null })) }) as unknown as Group
const everything = new Set<string>(PART_IDS)

it('knows a part of the simple car for every signal of the own car and every function', () => {
  const { parts: there } = partsCar(simpleCar(look('#aaaaaa')))
  for (const { role } of ROLES) for (const x of parts(role)!) expect(there.has(x), `${role}: ${x}`).toBe(true)
  for (const name of FUNCTION_NAMES) for (const x of parts(`function.${name}.state`)!) expect(there.has(x), `${name}: ${x}`).toBe(true)
  expect(PART_IDS.filter((x) => !there.has(x))).toEqual([])
})

it('points at what a signal is about', () => {
  expect(parts('wheel_speed_fl')).toEqual(['wheel_fl'])
  expect(parts('speed')).toEqual([]) // the whole car
  expect(parts('function.bsw.warning_left')).toEqual(['adas', 'corner_rl'])
  expect(parts('function.pdc.state')).toEqual(['adas', 'uss_front', 'uss_rear'])
})

it('finds the sensor by its name, its message, or the place where it is', () => {
  expect(parts('front_radar/object.3.distance_x')).toEqual(['radar'])
  expect(parts('rear_left_radar/object.3.distance_x')).toEqual(['corner_rl'])
  expect(parts('object.3.distance_x', 'CrFR_Obj3', 'CrFR_Obj3_PosX')).toEqual(['corner_fr'])
  expect(parts('health.blind', 'RadarHeader', 'Rear_Blind')).toEqual(['radar'])
  expect(parts('health.blind', 'Status', 'Cam_Blocked')).toEqual(['camera'])
  expect(parts('lane.left.offset', 'LaneLeft', 'C0')).toEqual(['camera'])
  expect(parts('rear_ultrasonic/object.1.distance_x')).toEqual(['uss_rear'])
  expect(parts('left/object.1.distance_x')).toEqual(['corner_rl'])
  expect(parts('rear_camera/object.1.distance_x')).toBeNull()
})

it('lists each signal once, and says what the car does not have', () => {
  const groups = [group('g1', 'Speeds', 'FL', 'Other'), group('g2', 'Brake', 'Pressure', 'Soc')]
  const rows = partRows({ signals: { brake: 'Pressure', pedal_pressure: 'Pressure', wheel_speed_fl: 'FL', battery_level: 'Soc', speed: 'gone' }, options }, groups, new Set(PART_IDS.filter((x) => x !== 'hv_battery')))
  expect(rows.map((x) => [x.signal.id, x.parts, partNames(x.parts)])).toEqual([['FL', ['wheel_fl'], 'Wheel, front left'], ['Pressure', ['pedals', 'brake_unit'], 'Brake pedal, Brake booster'], ['Soc', null, NOT_THERE]])
  expect(findRows(rows, 'wheel front').map((x) => x.signal.id)).toEqual(['FL'])
  expect(findRows(rows, 'battery').map((x) => x.signal.id)).toEqual(['Soc'])
  expect(partsOfChosen({ kind: 'message', id: 'g2' }, rows, everything)).toEqual(['pedals', 'brake_unit'])
  expect(partsOfChosen({ kind: 'part', id: 'hood' }, rows, everything)).toEqual(['hood'])
  expect(partsOfChosen({ kind: 'part', id: 'hood' }, rows, new Set())).toEqual([])
})

it('starts with the own car, because the sensors can have thousands of signals', () => {
  const groups = [group('g1', 'A_Obj1', 'X'), group('g2', 'B_ACC', 'State'), group('g3', 'C_Wheels', 'FL'), group('g4', 'D_Engine', 'Rpm')]
  const rows = partRows({ signals: { 'front_radar/object.1.distance_x': 'X', 'function.acc.state': 'State', wheel_speed_fl: 'FL', engine_speed: 'Rpm' }, options }, groups, everything)
  expect(rows.map((x) => x.signal.id)).toEqual(['FL', 'Rpm', 'State', 'X'])
})

it('has short names for parts that belong together', () => {
  expect(partNames(parts('tyre_pressure'))).toBe('All four wheels')
  expect(partNames(parts('function.pdc.state'))).toBe('Parking sensors, Driver assistance unit')
  expect(partNames([])).toBe('Whole car')
})

/** A file of somebody else: other depth, other materials, and things that are no part. */
function file() {
  const material = (name: string) => Object.assign(new MeshBasicMaterial(), { name })
  const node = (name: string, x: number, y: number, z = 0.3, ...names: string[]) => {
    const one = new Node()
    one.name = name
    for (const m of names.length ? names : ['plain']) one.add(new Mesh(new BoxGeometry(0.4, 0.2, 0.4), material(m)))
    one.position.set(x, y, z)
    return one
  }
  const car = new Node().add(node('shell', 1, 0, 1), node('door_fl', 1.5, 0.9), node('mirror_l', 1.8, 1), node('wheel_fl', 2.7, 0.8, 0.3, 'rubber', 'alloy'), node('engine', 3, 0), node('headlight_l', 3.5, 0.6, 0.6, 'bulb', 'amber', 'lens'), node('taillight_l', -0.9, 0.6), node('hood', 3, 0, 0.9))
  const deep = new Node().add(car)
  deep.position.x = 0.1 // must not get lost
  return deep
}

it('takes the parts out of a file, and gives everything else to the body', () => {
  const { parts, root } = partsCar(file())
  expect([...parts.keys()].sort()).toEqual(['body', 'door_fl', 'engine', 'headlight_l', 'hood', 'mirror_l', 'taillight_l', 'wheel_fl'])
  expect(parts.get('wheel_fl')!.home.toArray()).toEqual([expect.closeTo(2.8), expect.closeTo(0.8), expect.closeTo(0.3)])
  expect(root.children).toHaveLength(8)
})

it('drives with a car of a file', () => {
  const own = drivingCar(file())
  expect(own.front).toHaveLength(1)
  expect(own.front[0]!.position.x).toBeCloseTo(2.8)
  expect(own.wheels[0]!.tyre).toHaveLength(1)
  expect(own.heads).toHaveLength(1)
  expect([own.turns!.left.length, own.turns!.right.length]).toEqual([2, 0])
  openDoors(own, ['door_fl'])
  expect(own.inside.visible).toBe(true) // the engine
  expect(own.doors.door_fl!.rotation.z).not.toBe(0)
  expect(own.doors.door_fl!.position.y).toBeCloseTo(1) // its outside
  expect(own.doors.trunk).toBeUndefined()
})
