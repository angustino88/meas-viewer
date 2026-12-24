import { expect, it } from 'vitest'
import template from '../../../../docs/vehicle_mapping_template.csv?raw'
import type { Group, VehicleOptions } from '../../api/types'
import { signalsOf } from '../workspace/compare'
import type { Draft } from './vehicle'
import { keyOf, objectKey, ofObjects, others, readMapping, readTable, resolve, without, writeMapping } from './vehicleMap'

const options: VehicleOptions = {
  wheelbase: 2.7, ratio: 15, yaw_right: false, steering_right: false, path: 'auto', track: 1.55, wheel_radius: 0.32, speed_signal: false, objects_right: false, objects_ground: false, objects_center: false, objects_from: 3.65, lanes_right: false, lanes_from: 3.65,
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
  const { draft, problems } = read(['object.{n}.distance_x;Obj{n}_DistX', 'object.{n}.type;Class;Object_{n};;;;;1=car|2=truck', 'object.2.distance_y;Obj02_DistY;Object_02'])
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
  const { draft, problems } = read(['host.speed;Speed;Status;CAN 1;0,5;-1;m/s;', 'host.gear;Gear;;;;;;7=reverse', 'lane.left.curvature;LL_c2;;;2;;;', 'option.wheelbase;2,95', 'option.objects_positive;RIGHT', '# a comment', ';;;', 'host.brake;;'])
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

it('has the names of ASAM OSI, and knows the earlier ones', () => {
  const wheel = 'host_vehicle_data.vehicle_wheels.wheel_data'
  expect(keyOf(`${wheel}.axle_0.index_1.rotation_rate`)).toBe('wheel_speed_fl') // OSI counts from the right to the left
  expect(keyOf(`${wheel}.axle_1.index_0.rotation_rate`)).toBe('wheel_speed_rr')
  expect(keyOf('sensor_data.moving_object.{n}.base.position.x')).toBe('object.{n}.distance_x')
  expect(keyOf('sensor_data.moving_object.header.tracking_id')).toBe('object.id')
  expect(keyOf('sensor_data.moving_object.3.base.position.z')).toBe(null)
  expect(['host.speed', 'object.{n}.type', 'lane.left.offset', 'object.constructor', 'lane.middle.offset'].map(keyOf)).toEqual(['speed', 'object.{n}.type', 'lane.left.offset', null, null])
  const rows = ['host_vehicle_data.vehicle_motion.velocity.x;Speed', 'sensor_data.moving_object.{n}.base.position.y;Obj{n}_DistY']
  expect(read(rows)).toEqual(read(['host.speed;Speed', 'object.{n}.distance_y;Obj{n}_DistY']))
  expect(read(rows).problems).toEqual([])
})

it('says in which line something is wrong', () => {
  const twice = [...car, group('Status', ['Speed'], 'CAN 2')]
  const { draft, problems } = read([
    'host.speed;Speed', 'host.colour;Speed', 'host.gear;Gone;Status', 'object.{n}.distance_x;Obj01_DistX', 'object.1.distance_x;Obj{n}_DistX', 'object.{n}.size;Obj{n}_DistX',
    'host.gear;Gear;;;x', 'host.gear;Gear;;;;;;reverse', 'option.wheelbase;300', 'option.lanes_positive;up',
  ], twice)
  expect(draft).toEqual({ signals: {}, adjust: {}, options })
  expect(problems.map((x) => x.split(',')[0])).toEqual([2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((n) => `Line ${n}`))
  expect(problems[0]).toBe('Line 2, host.speed: Speed is in several messages. Fill in the message or the channel.')
  expect(problems[2]).toContain('Gone in Status is not in this recording')
  expect(ids(read(['host.speed;Speed;;CAN 2'], twice).draft)).toEqual({ speed: 'Speed' })
  expect(read(['option.speed_from;signal', 'host.wheel_speed_rl;Speed;;CAN 2;60;;rpm', 'option.wheel_radius;0,31'], twice).draft).toEqual({
    signals: { wheel_speed_rl: 'CAN 2/Status/Speed' }, adjust: { wheel_speed_rl: { factor: 60, offset: 0, unit: 'rpm', values: {} } }, options: { ...options, speed_signal: true, wheel_radius: 0.31 },
  })
  expect(() => readMapping('Speed\r\nGear', car, options)).toThrow('This is not a mapping')
  expect(() => readMapping('', car, options)).toThrow('This is not a mapping')
})

it('writes a file that means the same again', () => {
  const signals: Record<string, string> = { speed: 'CAN 1/Status/Speed', 'lane.left.offset': 'CAN 1/Lane/LL_c0' }
  for (const [n, x] of others(pick('CAN 1/Object_02/Obj02_DistX'), car)) signals[objectKey(n, 'distance_x')] = x.signal.id
  for (const [n, x] of others(pick('CAN 1/Object_01/Class'), car)) signals[objectKey(n, 'type')] = x.signal.id
  expect(ofObjects(signals, 'type').size).toBe(3)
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
  const { draft, problems } = read(['object.id;Obj_ID;Obj_1_General', 'object.distance_x;Obj_DistLong'], radar)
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
