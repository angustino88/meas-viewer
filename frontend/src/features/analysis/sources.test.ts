import { describe, expect, it } from 'vitest'
import type { Group } from '../../api/types'
import { objectsAt, seenId, shortSource, sourcesOf } from './sources'
import type { Seen } from './surroundings'

const group = (name: string, ...signals: string[]) => ({ name, source: 'CAN 1', signals: signals.map((x) => ({ id: `${name}/${x}`, name: x })) }) as unknown as Group
const groups = [group('Radar3', 'Obj03_DistX', 'Obj03_DistY', 'Obj03_Type'), group('List', 'ObjId', 'ObjDistX', 'ObjDistY'), group('Aeb', 'AEB_Status')]
const signals = {
  'radar/object.3.distance_x': 'Radar3/Obj03_DistX', 'radar/object.3.distance_y': 'Radar3/Obj03_DistY', 'radar/object.3.type': 'Radar3/Obj03_Type', 'radar/object.4.distance_x': 'gone',
  'object.id': 'List/ObjId', 'object.distance_x': 'List/ObjDistX', 'object.distance_y': 'List/ObjDistY', 'function.aeb.state': 'Aeb/AEB_Status',
}
const from = (kind: 'object' | 'function', n: string, sensor: string) => sourcesOf({ signals }, groups, kind, n, sensor)
const named = (...names: string[]) => names.map((name) => ({ value: name, label: name, signal: { name }, group: { name: 'Message' } })) as unknown as Parameters<typeof shortSource>[0]

describe('from which signals something comes', () => {
  it('knows those of one object of one sensor', () => {
    expect(from('object', '3', 'radar').map((x) => [x.label, x.signal.name, x.group.name])).toEqual([['Distance ahead', 'Obj03_DistX', 'Radar3'], ['Distance to the side', 'Obj03_DistY', 'Radar3'], ['Type', 'Obj03_Type', 'Radar3']])
    expect(from('object', '4', 'radar')).toEqual([]) // its signal is not in this recording
    expect(from('object', '3', 'camera')).toEqual([])
    expect(from('function', 'aeb', '').map((x) => x.signal.name)).toEqual(['AEB_Status'])
  })
  it('knows them when all objects are in one message', () => {
    expect(from('object', '17', '').map((x) => x.signal.name)).toEqual(['ObjDistX', 'ObjDistY', 'ObjId'])
    expect(shortSource(from('object', '17', ''), '17')).toBe('List')
  })
  it.each([
    [['Obj03_DistX', 'Obj03_DistY', 'Obj03_Type'], '3', 'Obj03_…'], [['Obj03_DistX', 'Obj03_DistY'], '3', 'Obj03_…'], [['DistX_Obj03', 'DistY_Obj03'], '3', '…_Obj03'],
    [['R1_Obj03DistX', 'R1_Obj03Type'], '3', 'R1_Obj03…'], [['Radar.obj[3].dx', 'Radar.obj[3].dy'], '3', 'Radar.obj[3].…'], [['Obj1_X', 'Obj1_Y'], '3', 'Message'], [['Only'], '3', 'Only'], [[], '3', ''],
  ])('%j are called %s in short', (names, n, short) => expect(shortSource(named(...names), n)).toBe(short))
})

it('finds the objects under the mouse, also turned ones', () => {
  const seen = (slot: string, x: number, y: number, more: Partial<Seen> = {}) => ({ sensor: 'radar', slot, x, y, length: 4, width: 2, heading: null, round: false, ...more }) as Seen
  const all = [seen('1', 10, 0), seen('2', 11, 0), seen('3', 30, 0, { heading: Math.PI / 2 }), seen('4', 50, 5, { round: true })]
  const at = (x: number, y: number, near = 0) => objectsAt(all, x, y, near, 0.35).map(seenId)
  expect(at(11.5, 0)).toEqual(['radar/2', 'radar/1']) // the closest one first
  expect([at(30, 1.8), at(31.8, 0)]).toEqual([['radar/3'], []])
  expect([at(50, 5.5), at(50, 5.5, 0.3)]).toEqual([[], ['radar/4']])
})
