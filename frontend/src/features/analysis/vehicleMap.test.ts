import { expect, it } from 'vitest'
import sensorTemplate from '../../../../docs/vehicle_mapping_template_sensors.csv?raw'
import example from '../../../../docs/vehicle_mapping_example.csv?raw'
import vocabulary from '../../../../backend/app/processing/vocabulary.py?raw'
import template from '../../../../docs/vehicle_mapping_template.csv?raw'
import type { Group, VehicleOptions } from '../../api/types'
import { signalsOf } from '../workspace/compare'
import type { Draft } from './vehicle'
import { FUNCTION_NAMES, FUNCTIONS, KIND_NAMES, KINDS, SENSOR_KINDS, SIDES, valuesOf } from './vehicleInputs'
import { adjusted, inputFor, isFunction, keyFor, keyOf, NEW_SENSOR, newSensor, numbersOf, others, readMapping, readTable, resolve, sensorsOf, without, withSuggestion, writeMapping } from './vehicleMap'

const options: VehicleOptions = {
  wheelbase: 2.7, ratio: 15, yaw_right: false, steering_right: false, acceleration_right: false, path: 'auto', track: 1.55, wheel_radius: 0.32, speed_signal: false, objects_right: false, objects_ground: false, objects_center: false, objects_from: 3.65, objects_from_z: 0.2, lanes_right: false, lanes_from: 3.65, sensors: {},
}
const group = (name: string, signals: string[], source = 'CAN 1') => ({ name, source, sample_count: 5, signals: signals.map((x) => ({ id: `${source}/${name}/${x}`, name: x, kind: 'numeric' })) }) as unknown as Group
const car = [
  group('Status', ['Speed', 'Gear']),
  ...[1, 2, 10].map((n) => group(`Object_${String(n).padStart(2, '0')}`, [`Obj${String(n).padStart(2, '0')}_DistX`, `Obj${String(n).padStart(2, '0')}_DistY`, 'Class'])),
  group('Lane', ['LL_c0', 'LL_c2']),
]
const ids = (draft: Draft) => Object.fromEntries(Object.entries(draft.signals).map(([key, id]) => [key, id.split('/').at(-1)]))
const pick = (id: string, groups = car) => signalsOf(groups).get(id)!
const read = (rows: string[], groups = car) => readMapping(['input;signal;message;channel;factor;offset;unit;values', ...rows].join('\r\n'), groups, options)

it('finds the signals of all objects with one row', () => {
  const { draft, problems } = read(['sensor_data.moving_object.{n}.base.position.x;Obj{n}_DistX', 'sensor_data.moving_object.{n}.candidate.type;Class;Object_{n};;;;;1=car|2=truck', 'sensor_data.moving_object.2.base.position.y;Obj02_DistY;Object_02'])
  expect(problems).toEqual([])
  expect(ids(draft)).toEqual({
    'object.1.distance_x': 'Obj01_DistX', 'object.2.distance_x': 'Obj02_DistX', 'object.10.distance_x': 'Obj10_DistX',
    'object.1.type': 'Class', 'object.2.type': 'Class', 'object.10.type': 'Class', 'object.2.distance_y': 'Obj02_DistY',
  })
  expect(draft.adjust['object.10.type']).toEqual({ factor: 1, offset: 0, unit: '', values: { 1: 'car', 2: 'truck' } })
  // The number in the message is the one in the signal.
  expect([...resolve('Obj{n}_DistX', 'Object_{n}', '', car).found.keys()]).toEqual(['1', '2', '10'])
  expect(resolve('Obj{n}_DistX', 'Object_01', '', car).found.size).toBe(1)
})

it('reads factors, units and options as Excel writes them', () => {
  const { draft, problems } = read(['host_vehicle_data.vehicle_motion.velocity.x;Speed;Status;CAN 1;0,5;-1;m/s;', 'host_vehicle_data.vehicle_powertrain.gear_transmission;Gear;;;;;;7=reverse', 'lane.left.curvature;LL_c2;;;2;;;', 'option.wheelbase;2,95', 'option.objects_positive;RIGHT', '# a comment', ';;;', 'host_vehicle_data.vehicle_brake_system.pedal_position_brake;;'])
  expect(problems).toEqual([])
  expect(draft.adjust.speed).toEqual({ factor: 0.5, offset: -1, unit: 'm/s', values: {} })
  expect(draft.adjust.gear!.values).toEqual({ 7: 'reverse' })
  expect(draft.adjust['lane.left.curvature']!.factor).toBe(2)
  expect(draft.options).toEqual({ ...options, wheelbase: 2.95, objects_right: true })
  expect(ids(draft)).toEqual({ speed: 'Speed', gear: 'Gear', 'lane.left.curvature': 'LL_c2' })
})

it('has an empty template with every input', () => {
  // After a change of the inputs, write this into docs/vehicle_mapping_template.csv.
  expect(template.replace(/^\uFEFF/, '')).toBe(writeMapping({ signals: {}, adjust: {}, options }, []).replace(/^\uFEFF/, ''))
  const { draft, problems } = readMapping(template, car, options)
  expect(problems).toEqual([])
  expect(draft).toEqual({ signals: {}, adjust: {}, options })
  const filled = template.replace('host_vehicle_data.vehicle_motion.velocity.x,', 'host_vehicle_data.vehicle_motion.velocity.x,Speed')
  expect(ids(readMapping(filled, car, options).draft)).toEqual({ speed: 'Speed' })
})

it('has the names of ASAM OSI', () => {
  const wheel = 'host_vehicle_data.vehicle_wheels.wheel_data'
  expect(keyOf(`${wheel}.axle_0.index_1.rotation_rate`)).toBe('wheel_speed_fl') // OSI counts from the right to the left
  expect(keyOf(`${wheel}.axle_1.index_0.rotation_rate`)).toBe('wheel_speed_rr')
  expect(keyOf('sensor_data.moving_object.{n}.base.position.x')).toBe('object.{n}.distance_x')
  expect(keyOf('sensor_data.moving_object.header.tracking_id')).toBe('object.id')
  expect(keyOf('sensor_data.moving_object.3.base.position.w')).toBe(null)
  expect(['lane.left.offset', 'lane.middle.offset', 'constructor'].map(keyOf)).toEqual(['lane.left.offset', null, null])
})

it('reads several sensors, each with its place', () => {
  const both = [...car, ...[1, 2].map((n) => group(`Cam_${n}`, [`Cam${n}_X`, `Cam${n}_Y`, `Cam${n}_H`, `Cam${n}_Z`], 'CAN 2'))]
  const { draft, problems } = read([
    'sensor_data.front_radar.mounting_position.position.x;3,7', // before its signals
    'sensor_data.front_radar.moving_object.{n}.base.position.x;Obj{n}_DistX;;;-1',
    'sensor_data.front_camera.moving_object.{n}.base.position.x;Cam{n}_X',
    'sensor_data.front_camera.lane.left.offset;LL_c0',
    'sensor_data.front_camera.mounting_position.orientation.yaw;-90;;;;;deg',
    'sensor_data.front_camera.option.objects_positive;right',
    'sensor_data.front_camera.mounting_position.position.z;0,93',
    'sensor_data.front_camera.moving_object.{n}.base.dimension.height;Cam{n}_H',
    'sensor_data.front_camera.moving_object.{n}.base.position.z;Cam{n}_Z',
    'sensor_data.rear_radar.mounting_position.position.x;-1', // has no signals
  ], both)
  expect(problems).toEqual([])
  expect(ids(draft)).toEqual({
    'front_radar/object.1.distance_x': 'Obj01_DistX', 'front_radar/object.2.distance_x': 'Obj02_DistX', 'front_radar/object.10.distance_x': 'Obj10_DistX',
    'front_camera/object.1.distance_x': 'Cam1_X', 'front_camera/object.2.distance_x': 'Cam2_X', 'front_camera/lane.left.offset': 'LL_c0',
    'front_camera/object.1.height': 'Cam1_H', 'front_camera/object.2.height': 'Cam2_H', 'front_camera/object.1.distance_z': 'Cam1_Z', 'front_camera/object.2.distance_z': 'Cam2_Z',
  })
  expect(draft.adjust['front_radar/object.2.distance_x']!.factor).toBe(-1)
  expect(draft.options).toEqual({ ...options, sensors: { front_radar: { ...NEW_SENSOR, x: 3.7 }, front_camera: { ...NEW_SENSOR, z: 0.93, yaw: -90, objects_right: true } } })
  expect(sensorsOf(draft)).toEqual(['front_radar', 'front_camera'])
  // The file that is written means the same again.
  const text = writeMapping(draft, both)
  expect(text).toContain('sensor_data.front_camera.moving_object.{n}.base.position.x,Cam{n}_X,')
  expect(text).toContain('sensor_data.front_camera.mounting_position.orientation.yaw,-90,,,,,deg,')
  expect(text).not.toContain('sensor_data.moving_object') // nothing without a name is used
  expect(readMapping(text, both, options)).toEqual({ draft, problems: [] })
  // Without and with a name, next to each other
  const mixed: Draft = { ...draft, signals: { ...draft.signals, 'object.1.distance_y': 'CAN 1/Object_01/Obj01_DistY' }, options: { ...draft.options, objects_from: 0 } }
  expect(sensorsOf(mixed)).toEqual(['', 'front_radar', 'front_camera'])
  expect(readMapping(writeMapping(mixed, both), both, options).draft).toEqual(mixed)
})

it('does not guess the angle of a sensor', () => {
  const yaw = (cells: string) => read([`sensor_data.left.mounting_position.orientation.yaw;${cells}`, 'sensor_data.left.lane.left.offset;LL_c0'])
  expect(yaw('1').problems).toEqual(['Line 2, sensor_data.left.mounting_position.orientation.yaw: write deg or rad in the column “unit”.'])
  expect(yaw('0').draft.options.sensors.left!.yaw).toBe(0)
  expect(yaw('1,5708;;;;;rad').draft.options.sensors.left!.yaw).toBeCloseTo(90, 3)
  expect(yaw('200;;;;;deg').problems[0]).toContain('from -180 to 180 deg')
  expect(yaw('left;;;;;deg').problems[0]).toContain('from -180 to 180 deg')
})

it('says what is wrong with the name of a sensor', () => {
  const rows = ['front-radar', 'constructor', '1st', 'x'.repeat(33)].map((x) => `sensor_data.${x}.lane.left.offset;LL_c0`)
  const { draft, problems } = read(rows)
  expect(draft.signals).toEqual({})
  expect(problems).toHaveLength(4)
  expect(problems[0]).toContain('write the name of the sensor with a to z')
  expect(read(Array.from({ length: 21 }, (_, i) => `sensor_data.s${i}.lane.left.offset;LL_c0`)).problems).toEqual(['Line 22, sensor_data.s20.lane.left.offset: there can be 20 sensors at most.'])
  expect(keyOf('sensor_data.front_radar.moving_object.{n}.candidate.type')).toBe('front_radar/object.{n}.type')
  expect(keyOf('sensor_data.front_radar.host_vehicle_data.vehicle_motion.velocity.x')).toBe(null)
})

/** Radars see no signs and no lines, so these rows would only be in the way. */
const usual = (text: string) => text.split('\r\n').filter((x) => !/^sensor_data\.\w*radar\.(lane|traffic_sign|traffic_light|free_space|speed_limit|road)\./.test(x)).join('\r\n')

it('has an empty template for several sensors', () => {
  const place = (x: number, y = 0, yaw = 0, z = 0.2) => ({ ...NEW_SENSOR, x, y, z, yaw })
  const empty = { signals: {}, adjust: {}, options: { ...options, sensors: { front_radar: place(3.65), front_camera: place(1.9, 0, 0, 0.9), front_left_radar: place(3.4, 0.8, 50), front_right_radar: place(3.4, -0.8, -50), rear_left_radar: place(-0.8, 0.8, 130), rear_right_radar: place(-0.8, -0.8, -130) } } }
  expect(sensorTemplate.replace(/^\uFEFF/, '')).toBe(usual(writeMapping(empty, [])).replace(/^\uFEFF/, ''))
  expect(readMapping(sensorTemplate, car, options)).toEqual({ draft: { signals: {}, adjust: {}, options }, problems: [] })
})

it('says in which line something is wrong', () => {
  const twice = [...car, group('Status', ['Speed'], 'CAN 2')]
  const { draft, problems } = read([
    'host_vehicle_data.vehicle_motion.velocity.x;Speed', 'host_vehicle_data.colour;Speed', 'host_vehicle_data.vehicle_powertrain.gear_transmission;Gone;Status', 'sensor_data.moving_object.{n}.base.position.x;Obj01_DistX', 'sensor_data.moving_object.1.base.position.x;Obj{n}_DistX', 'sensor_data.moving_object.{n}.size;Obj{n}_DistX',
    'host_vehicle_data.vehicle_powertrain.gear_transmission;Gear;;;x', 'host_vehicle_data.vehicle_powertrain.gear_transmission;Gear;;;;;;reverse', 'option.wheelbase;300', 'option.lanes_positive;up',
  ], twice)
  expect(draft).toEqual({ signals: {}, adjust: {}, options })
  expect(problems.map((x) => x.split(',')[0])).toEqual([2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((n) => `Line ${n}`))
  expect(problems[0]).toBe('Line 2, host_vehicle_data.vehicle_motion.velocity.x: Speed is in several messages. Fill in the message or the channel.')
  expect(problems[2]).toContain('Gone in Status is not in this recording')
  expect(ids(read(['host_vehicle_data.vehicle_motion.velocity.x;Speed;;CAN 2'], twice).draft)).toEqual({ speed: 'Speed' })
  expect(read(['option.speed_from;signal', 'host_vehicle_data.vehicle_wheels.wheel_data.axle_1.index_1.rotation_rate;Speed;;CAN 2;60;;rpm', 'option.wheel_radius;0,31'], twice).draft).toEqual({
    signals: { wheel_speed_rl: 'CAN 2/Status/Speed' }, adjust: { wheel_speed_rl: { factor: 60, offset: 0, unit: 'rpm', values: {} } }, options: { ...options, speed_signal: true, wheel_radius: 0.31 },
  })
  expect(() => readMapping('Speed\r\nGear', car, options)).toThrow('This is not a mapping')
  expect(() => readMapping('', car, options)).toThrow('This is not a mapping')
})

it('writes a file that means the same again', () => {
  const signals: Record<string, string> = { speed: 'CAN 1/Status/Speed', 'lane.left.offset': 'CAN 1/Lane/LL_c0' }
  for (const [n, x] of others(pick('CAN 1/Object_02/Obj02_DistX'), car)) signals[keyFor('object', n, 'distance_x')] = x.signal.id
  for (const [n, x] of others(pick('CAN 1/Object_01/Class'), car)) signals[keyFor('object', n, 'type')] = x.signal.id
  expect(numbersOf(signals, 'object', 'type').size).toBe(3)
  const type = { factor: 1, offset: 0, unit: '', values: { 1: 'car', 2: 'truck, "big"' } }
  const draft: Draft = {
    signals: { ...signals, 'object.2.distance_y': 'CAN 1/Object_02/Obj02_DistY' }, options: { ...options, wheelbase: 3.1, lanes_right: true, objects_ground: true },
    adjust: { speed: { factor: -0.5, offset: 2, unit: 'mph', values: {} }, 'object.1.type': type, 'object.2.type': type, 'object.10.type': type },
  }
  const text = writeMapping(draft, car)
  expect(text).toContain('sensor_data.moving_object.{n}.base.position.x,Obj{n}_DistX,,CAN 1,')
  expect(text).toContain('sensor_data.moving_object.{n}.candidate.type,Class,Object_{n},CAN 1,')
  expect(text).toContain('sensor_data.moving_object.2.base.position.y,Obj02_DistY,Object_02,CAN 1,')
  expect(text).toContain('host_vehicle_data.vehicle_powertrain.gear_transmission,,,') // to fill in
  const again = readMapping(text, car, options)
  expect(again).toEqual({ draft, problems: [] })
})

it('keeps one row for each object when they are not alike', () => {
  const draft: Draft = { signals: { 'object.1.distance_x': 'CAN 1/Object_01/Obj01_DistX', 'object.2.distance_x': 'CAN 1/Object_10/Obj10_DistX' }, adjust: {}, options }
  const text = writeMapping(draft, car)
  expect(text).toContain('sensor_data.moving_object.1.base.position.x,Obj01_DistX')
  expect(text).toContain('sensor_data.moving_object.2.base.position.x,Obj10_DistX')
  expect(readMapping(text, car, options).draft.signals).toEqual(draft.signals)
})

it('knows radars that send all objects in the same message', () => {
  const radar = [group('Obj_1_General', ['Obj_ID', 'Obj_DistLong']), group('Obj_3_Extended', ['Obj_ID', 'Obj_Length'])]
  expect([...others(pick('CAN 1/Obj_1_General/Obj_DistLong', radar), radar).keys()]).toEqual([''])
  expect([...others(pick('CAN 1/Obj_1_General/Obj_ID', radar), radar, true).keys()]).toEqual([''])
  const { draft, problems } = read(['sensor_data.moving_object.header.tracking_id;Obj_ID;Obj_1_General', 'sensor_data.moving_object.base.position.x;Obj_DistLong'], radar)
  expect(problems).toEqual([])
  expect(ids(draft)).toEqual({ 'object.id': 'Obj_ID', 'object.distance_x': 'Obj_DistLong' })
  const text = writeMapping(draft, radar)
  expect(text).toContain('sensor_data.moving_object.header.tracking_id,Obj_ID,Obj_1_General')
  expect(text).toContain('sensor_data.moving_object.base.dimension.length,,') // the empty rows fit to it
  expect(readMapping(text, radar, options).draft).toEqual(draft)
})

it('reads tables with any separator', () => {
  expect(readTable('a,"b ""c"", d"\r\n1,2')).toEqual([['a', 'b "c", d'], ['1', '2']])
  expect(readTable('a\tb,c\n1\t2')).toEqual([['a', 'b,c'], ['1', '2']])
  expect(readTable('sep=;\na;b')[1]).toEqual(['a', 'b'])
})

it('forgets what a mapping changed at a signal that was replaced', () => {
  const draft: Draft = { signals: { speed: 'a', gear: 'b' }, adjust: { speed: { factor: 2, offset: 0, unit: '', values: {} } }, options }
  expect(without(draft, (key) => key === 'speed')).toEqual({ signals: { gear: 'b' }, adjust: {} })
})

it('has a name for every value that the server knows, and no other', () => {
  const table = vocabulary.slice(vocabulary.indexOf('VALUES: dict'), vocabulary.indexOf('SIDES = ')).replace(/#.*/g, '').replace(/ +$/gm, '')
  const shared = (name: string) => [...new RegExp(`^${name} = \\{(.*)\\}`, 'm').exec(vocabulary)![1]!.matchAll(/"(\w+)":/g)].map((x) => x[1]!)
  const server = Object.fromEntries([...table.matchAll(/^ {4}"(\w+)": \{([\s\S]*?)\},?$/gm)].map(([, kind, body]) => [kind,
    [...(body!.includes('**_FOUND') ? shared('_FOUND') : []), ...(body!.includes('**_PLACE') ? shared('_PLACE') : []), ...[...body!.matchAll(/"(\w+)":/g)].map((x) => x[1]!)].sort()]))
  expect(server).toEqual(Object.fromEntries(KIND_NAMES.map((x) => [x, Object.keys(KINDS[x].values).sort()])))
  expect(vocabulary).toContain(`SIDES = (${Object.keys(SIDES).map((x) => `"${x}"`).join(', ')})`)
})

it('knows which values each function has, as the server does', () => {
  const said = (name: string) => new RegExp(`^${name} = f?"(.*)"`, 'm').exec(vocabulary)![1]!
  const [warns, sides] = [said('_WARNS'), said('_SIDES').replace('{_WARNS}', said('_WARNS'))]
  const table = vocabulary.slice(vocabulary.indexOf('FUNCTIONS = {'), vocabulary.indexOf('LISTED = '))
  const server = Object.fromEntries([...table.matchAll(/^ {4}"(\w+)": (?:f?"(.*?)"|_(\w+)),/gm)].map(([, name, text, same]) => [name,
    (text ? text.replace('{_WARNS}', warns).replace('{_SIDES}', sides) : same === 'SIDES' ? sides : warns).split(' ').sort()]))
  expect(server).toEqual(Object.fromEntries(FUNCTION_NAMES.map((x) => [x, Object.keys(valuesOf('function', x)).sort()])))
  for (const n of FUNCTION_NAMES) for (const value of FUNCTIONS[n].values.split(' ')) expect(keyOf(inputFor('function', n, value))).toBe(`function.${n}.${value}`)
  const name = 'host_vehicle_data.vehicle_automated_driving_function'
  expect(inputFor('function', 'aeb', 'override')).toBe(`${name}.automatic_emergency_braking.driver_override.active`)
  expect([`${name}.adaptive_cruise_control.warning_left`, `${name}.autopilot.state`, `sensor_data.radar.${name}.adaptive_cruise_control.state`].map(keyOf)).toEqual([null, null, null])
})

it('keeps the functions of the car apart from its sensors', () => {
  const draft: Draft = { signals: { 'function.aeb.state': 'a', 'function.bsw.warning_left': 'l', 'function.bsw.warning_right': 'r', 'function.ldw.warning_left': 'x' }, adjust: {}, options }
  expect(sensorsOf(draft)).toEqual([])
  const to = { factor: 1, offset: 0, unit: '', values: { 3: 'warning' } }
  expect(Object.keys(adjusted(draft, 'function.aeb.state', to))).toEqual(['function.aeb.state'])
  expect(Object.keys(adjusted(draft, 'function.bsw.warning_right', to)).sort()).toEqual(['function.bsw.warning_left', 'function.bsw.warning_right'])
  // A suggestion only adds the functions that have no signal yet.
  const mine = { ...draft, signals: { 'function.aeb.state': 'mine', 'front_radar/object.1.distance_x': 'mine' } }
  expect(withSuggestion(mine, { signals: { 'function.aeb.state': 's', 'function.aeb.ttc': 's', 'function.acc.state': 's' }, adjust: {} }).signals).toEqual({ ...mine.signals, 'function.acc.state': 's' })
})

it('starts a new sensor where one with such a name usually is', () => {
  const place = (name: string) => { const { x, y, yaw } = newSensor(name); return [x, y, yaw] }
  expect(['front_radar', 'rear_left_radar', 'radar_rr', 'front_right_radar', 'rear_radar', 'left_radar', 'my_sensor'].map(place)).toEqual([[3.65, 0, 0], [-0.8, 0.8, 130], [-0.8, -0.8, -130], [3.4, -0.8, -50], [-0.9, 0, 180], [2, 0.8, 90], [3.65, 0, 0]])
  expect(place('rear_camera')).toEqual([-0.9, 0, 180])
})

it('finds every input again by its name in the file', () => {
  for (const kind of SENSOR_KINDS) for (const value of Object.keys(valuesOf(kind))) for (const sensor of ['', 'front_camera']) {
    const { how } = KINDS[kind]
    const n = how === 'numbered' ? '7' : how === 'sides' ? 'road_edge_left' : ''
    expect(keyOf(inputFor(kind, n, value, sensor))).toBe(keyFor(kind, n, value, sensor))
    if (how === 'numbered') expect(keyOf(inputFor(kind, '{n}', value, sensor))).toBe(keyFor(kind, '{n}', value, sensor))
  }
  expect(keyOf('sensor_data.front_camera.traffic_light.{n}.candidate.classification.color')).toBe('front_camera/light.{n}.color')
  expect(['health.blind', 'free_space.{n}.x', 'free_space.valid', 'free_space.x', 'lane.x.c0', 'health.3.blind'].map(keyOf)).toEqual(['health.blind', 'point.{n}.x', 'space.valid', null, null, null])
})

it('reads the example, and writes everything in it again', () => {
  const names = readTable(example).slice(1).map((x) => x[1]!).filter((x) => /^[A-Z]/.test(x))
  const all = [group('All', names.flatMap((x) => (x.includes('{n}') ? [1, 2].map((n) => x.replace('{n}', String(n))) : [x])))]
  const { draft, problems } = readMapping(example, all, options)
  expect(problems).toEqual([])
  expect(sensorsOf(draft)).toEqual(['front_radar', 'front_camera', 'front_left_radar', 'rear_left_radar', 'rear_right_radar'])
  expect(draft.adjust['front_radar/object.2.state']!.values).toEqual({ 0: 'measured', 1: 'predicted' })
  expect(readMapping(writeMapping(draft, all), all, options)).toEqual({ draft, problems: [] })
})

it('has an example of every input', () => {
  const there = new Set(readTable(example).slice(1).map((x) => keyOf(x[0]!)?.replace(/^\w+\//, '')))
  const all = readTable(template).slice(1).map((x) => keyOf(x[0]!)).filter((x) => x !== null)
  // A line is sent as distance, angle and curvature, or as c0 to c3. The example has both: lines in the first way, edges in the other one.
  const other = /^lane\.(?!road_edge)\w+\.c[0-3]$|^lane\.road_edge_\w+\.(?!c[0-3]$|range$|valid$|type$)/
  expect(all.length).toBeGreaterThan(150)
  expect(all.filter((x) => !isFunction(x) && !other.test(x) && !there.has(x))).toEqual([])
  // Nobody has all functions with all their values.
  const functions = [...there].filter((x) => x && isFunction(x)).map((x) => x!.split('.')[1])
  expect([...new Set(functions)]).toEqual(['acc', 'fcw', 'aeb', 'eba', 'ldw', 'lka', 'bsw', 'lca', 'rcta', 'aes', 'rcw', 'rear_aeb', 'dow', 'pdc'])
})

it('gives the numbers of all objects and lines a meaning at once', () => {
  const plain = { factor: 1, offset: 0, unit: '', values: {} }
  const signals = Object.fromEntries(['gear', 'a/object.1.type', 'a/object.2.type', 'b/object.1.type', 'a/lane.left.type', 'a/lane.right.type', 'a/lane.road_edge_left.type'].map((key) => [key, key]))
  const to = { ...plain, values: { 1: 'truck' } }
  expect(adjusted({ signals, adjust: {} }, 'a/object.1.type', to)).toEqual({ 'a/object.1.type': to, 'a/object.2.type': to }) // the other sensor has numbers of its own
  expect(Object.keys(adjusted({ signals, adjust: {} }, 'a/lane.left.type', to))).toEqual(['a/lane.left.type', 'a/lane.right.type'])
  expect(adjusted({ signals, adjust: { gear: to } }, 'gear', plain)).toEqual({}) // as in the file again
  // The right line counts to the other side, and stays like that. What a mapping says differently about one object stays too.
  const right = { ...plain, factor: -1 }
  expect(adjusted({ signals, adjust: { 'a/lane.right.type': right } }, 'a/lane.left.type', { ...to, factor: 2 })).toEqual({ 'a/lane.left.type': { ...to, factor: 2 }, 'a/lane.right.type': { ...right, values: to.values } })
  const other = { ...plain, values: { 1: 'car' } }
  expect(adjusted({ signals, adjust: { 'a/object.2.type': other } }, 'a/object.1.type', to)).toEqual({ 'a/object.1.type': to, 'a/object.2.type': other })
})

it('adds what no sensor tells yet from a suggestion', () => {
  const found = { signals: { speed: 'v', 'object.1.distance_x': 'x', 'sign.1.type': 's', 'light.1.color': 'c', 'health.blind': 'b', 'lane.left.curvature': 'l' }, adjust: { 'lane.left.curvature': { factor: 2, offset: 0, unit: '', values: {} } } }
  // Without named sensors, everything is new.
  expect(withSuggestion({ signals: { speed: 'old', 'object.9.distance_x': 'old' }, adjust: {}, options }, found)).toEqual({ ...found, options })
  // Those with a name keep all that they have. A second list of the same objects would only double them.
  const mine = { signals: { 'front_radar/object.1.distance_x': 'mine', 'front_radar/lane.left.offset': 'mine' }, adjust: {}, options: { ...options, sensors: { front_radar: NEW_SENSOR } } }
  const both = withSuggestion(mine, found)
  expect(both.signals).toEqual({ ...mine.signals, speed: 'v', 'sign.1.type': 's', 'light.1.color': 'c' })
  expect(both.adjust).toEqual({})
  expect(both.options).toEqual(mine.options)
})

it('takes what the numbers of a learned signal mean, but not of one that is only alike', () => {
  const theirs = { ...options, yaw_right: true, objects_right: true, wheelbase: 9 }
  const found = { signals: { yaw_rate: 'y', 'object.1.distance_y': 'd' }, adjust: {}, options: theirs, learned: { yaw_rate: 1 } }
  const nothing = { signals: {}, adjust: {}, options }
  expect(withSuggestion(nothing, found).options).toEqual({ ...options, yaw_right: true })
  expect(withSuggestion(nothing, { ...found, learned: { 'object.1.distance_y': 3 } }).options).toEqual({ ...options, objects_right: true })
  expect(withSuggestion(nothing, { ...found, learned: {} }).options).toEqual(options)
})
