import { expect, it } from 'vitest'
import api from '../../../../backend/app/api/v1/vehicle.py?raw'
import units from '../../../../backend/app/processing/units.py?raw'
import vocabulary from '../../../../backend/app/processing/vocabulary.py?raw'
import { guideOf, meaningOf, QUANTITIES, unitProblem } from './inputGuide'
import { ROLES } from './vehicle'
import { FUNCTION_NAMES, KIND_NAMES, KINDS, SIDES, valuesOf } from './vehicleInputs'

/** One key for each input that there is. */
const AROUND = KIND_NAMES.flatMap((kind) => kind === 'function' ? FUNCTION_NAMES.flatMap((n) => Object.keys(valuesOf(kind, n)).map((v) => `function.${n}.${v}`))
  : Object.keys(KINDS[kind].values).map((v) => [kind, ...(KINDS[kind].how === 'numbered' ? ['1'] : KINDS[kind].how === 'sides' ? [Object.keys(SIDES)[0]] : []), v].join('.')))
const ALL = [...ROLES.map((x) => x.role as string), ...AROUND]

it('explains every input', () => {
  for (const key of ALL) {
    const guide = guideOf(key)
    for (const text of [guide.what, guide.units, guide.use]) expect(text.replaceAll('**', ''), key).toMatch(/^[A-Z0-9%°k].*[.]$|^(km|m|s|rad|dBsm|rpm|bar|1\/m).*\.$/)
    for (const text of Object.values(guide)) expect(text.split('**').length % 2, key).toBe(1)
    expect(Object.values(guide).join(' '), key).not.toMatch(/undefined|OSI|Values:|\{n\}|column|\d=|\.\./)
  }
})

it('knows the units that the server knows', () => {
  const server = (kind: string) => [...new RegExp(`"${kind}": \\{([^}]*)\\}`).exec(units)![1]!.matchAll(/"([^"]+)": \(/g)].map((x) => x[1])
  for (const [kind, all] of Object.entries(QUANTITIES)) expect(all, kind).toEqual(server(kind))
})

it('takes a signal without a unit for the same one as the server', () => {
  const kinds = new Map(Object.entries(QUANTITIES).flatMap(([kind, all]) => all.flatMap((names) => names.split(' ').map((x) => [x, kind] as const))))
  const constants = Object.fromEntries([...vocabulary.matchAll(/^([A-Z]+) = (?:\("[^"]*", ("[^"]*"), "[^"]*"\)|("\w+"))/gm)].map((x) => [x[1]!, x[2] ? [kinds.get(JSON.parse(x[2])), JSON.parse(x[2])] : JSON.parse(x[3]!)]))
  const read = (text: string) => Object.fromEntries([...text.matchAll(/"(\w+)": (?:\("[^"]*", "([^"]*)", "[^"]*"\)|([A-Z]+)\b)/g)].map((x) => [x[1]!, x[2] !== undefined ? [kinds.get(x[2]), x[2]] : constants[x[3]!]]))
  const spread = (name: string) => read(new RegExp(`^${name} = \\{(.*)\\}`, 'm').exec(vocabulary)![1]!)
  const table = vocabulary.slice(vocabulary.indexOf('VALUES: dict'), vocabulary.indexOf('SIDES = ')).replace(/#.*/g, '').replace(/ +$/gm, '')
  const server = Object.fromEntries([...table.matchAll(/^ {4}"(\w+)": \{([\s\S]*?)\},?$/gm)].map(([, kind, body]) => [kind, { ...(body!.includes('**_FOUND') && spread('_FOUND')), ...(body!.includes('**_PLACE') && spread('_PLACE')), ...read(body!) }]))
  for (const key of AROUND) { const parts = key.split('.'); expect(meaningOf(key), key).toEqual(server[parts[0]!]![parts.at(-1)!]) }
  const car = { ...read(api.slice(api.indexOf('UNITS = {'), api.indexOf('EXTRA = '))), ...read(vocabulary.slice(vocabulary.indexOf('INSTRUMENTS = {'), vocabulary.indexOf('FORCES = '))) }
  expect(Object.keys(car).length).toBeGreaterThan(15)
  for (const { role } of ROLES) expect(meaningOf(role), role).toEqual(role.startsWith('wheel_speed_') ? ['speed', 'km/h'] : car[role] ?? null)
})

it('says when a unit cannot be right', () => {
  expect(unitProblem('steering', 'Nm')).toBe('The unit Nm does not fit. Possible: °, rad. Is it the right signal?'.replace(', rad', ' or rad'))
  for (const [key, unit] of [['steering', '°'], ['steering', ''], ['steering', '-'], ['speed', 'KM/H'], ['yaw_rate', '[°/s]'], ['acceleration_x', 'm/s²'], ['wheel_speed_fl', '1/min'], ['wheel_speed_fl', 'rad/s'], ['gear', 'Nm'], ['outside_temperature', '°C'], ['a/object.3.type', 'm'], ['a/object.3.distance_x', 'cm']] as const) expect(unitProblem(key, unit), `${key} ${unit}`).toBe(null)
  for (const [key, unit] of [['speed', 'rpm'], ['yaw_rate', 'deg'], ['a/object.3.distance_x', 'm/s'], ['function.aeb.ttc', '%']] as const) expect(unitProblem(key, unit), key).toContain('does not fit')
})

it('writes what only the mapping file needs in the words of the screen', () => {
  expect(guideOf('function.aeb.state').what).toContain('Automatic emergency braking. What it does now. For example: 0 is off, 1 is unavailable')
  expect(guideOf('front_camera/lane.left.offset')).toMatchObject({ unit: 'm', what: 'Left. Distance to the line at the camera.' })
  expect(guideOf('object.heading').units).toBe('rad or °. Without a unit, rad is used.')
  expect(guideOf('speed').units).toBe('km/h, m/s, mph or kn. Without a unit, km/h is used.')
})
