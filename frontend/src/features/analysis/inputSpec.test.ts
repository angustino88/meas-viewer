import { expect, it } from 'vitest'
import api from '../../../../backend/app/api/v1/vehicle.py?raw'
import units from '../../../../backend/app/processing/units.py?raw'
import vocabulary from '../../../../backend/app/processing/vocabulary.py?raw'
import meanings from '../../../../backend/app/processing/meanings.py?raw'
import { meaningOf, usualNames, QUANTITIES, specOf, STATES, unitProblem } from './inputSpec'
import { ROLES } from './vehicle'
import { FUNCTION_NAMES, KIND_NAMES, KINDS, SIDES, valuesOf } from './vehicleInputs'

/** One key for each input that there is. */
const AROUND = KIND_NAMES.flatMap((kind) => kind === 'function' ? FUNCTION_NAMES.flatMap((n) => Object.keys(valuesOf(kind, n)).map((v) => `function.${n}.${v}`))
  : Object.keys(KINDS[kind].values).map((v) => [kind, ...(KINDS[kind].how === 'numbered' ? ['1'] : KINDS[kind].how === 'sides' ? [Object.keys(SIDES)[0]] : []), v].join('.')))
const ALL = [...ROLES.map((x) => x.role as string), ...AROUND]

it('has a specification for every input', () => {
  for (const key of ALL) {
    const { unit, ...spec } = specOf(key)
    for (const [name, text] of Object.entries(spec)) {
      if (text === undefined) continue
      expect(text, `${key} ${name}`).toMatch(/^[^ ].*[^. ]\.$/)
      expect(text.split('**').length % 2, key).toBe(1)
      expect(text, key).not.toMatch(/undefined|OSI|column|\d=|\.\./)
    }
    const measured = Array.isArray(meaningOf(key))
    expect(!!unit, key).toBe(measured)
    if (measured) expect(spec.range, key).toMatch(/\d/)
    else expect(spec.values ?? spec.range ?? (meaningOf(key) === 'id' || key.endsWith('.id') || undefined), key).toBeDefined()
    if (spec.range?.startsWith('-') && !/temperature|rcs|health/.test(key)) expect(spec.positive, key).toBeDefined()
  }
})

it('only says what the signal is, and nothing about others', () => {
  for (const key of ALL) for (const text of Object.values(specOf(key))) expect(text ?? '', key).not.toMatch(/confuse|not of|not the|similar|another signal|other signal|wrong|often called|\w_\w/i)
  for (const { role } of ROLES) for (const name of usualNames(role).split(', ')) if (/[a-z][A-Z]|_/.test(name)) expect(Object.values(specOf(role)).join(' ')).not.toContain(name)
})

it('knows the states that the server knows', () => {
  const table = meanings.slice(meanings.indexOf('_CHOICES = {'), meanings.indexOf('_EDGES = ')).replace(/#.*/g, '').replaceAll('*POINTS', /^POINTS = \[([^\]]*)\]/m.exec(meanings)![1]!)
  const server = Object.fromEntries([...table.matchAll(/"([\w.]+)": \[([^\]]*)\]/g)].map((x) => [x[1]!, [...x[2]!.matchAll(/"([^"]+)"/g)].map((y) => y[1])]))
  const { 'function.warning_left': left, 'function.warning_right': right, ...others } = STATES
  expect(others).toEqual(server)
  const sides = [...(/WARNINGS\[1:\], \[([^\]]*)\]/.exec(meanings)![1]!).matchAll(/"([^"]+)"/g)].map((x) => x[1])
  expect([left, right]).toEqual([sides, sides])
  expect(specOf('lane.road_edge_left.type').values).toMatch(/^Curb, guard rail or grass\./)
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
  expect(unitProblem('steering', 'Nm')).toBe('The unit Nm does not fit. This input needs ° or rad.')
  for (const [key, unit] of [['steering', '°'], ['steering', ''], ['steering', '-'], ['speed', 'KM/H'], ['yaw_rate', '[°/s]'], ['acceleration_x', 'm/s²'], ['wheel_speed_fl', '1/min'], ['wheel_speed_fl', 'rad/s'], ['gear', 'Nm'], ['outside_temperature', '°C'], ['a/object.3.type', 'm'], ['a/object.3.distance_x', 'cm']] as const) expect(unitProblem(key, unit), `${key} ${unit}`).toBe(null)
  for (const [key, unit] of [['speed', 'rpm'], ['yaw_rate', 'deg'], ['a/object.3.distance_x', 'm/s'], ['function.aeb.ttc', '%']] as const) expect(unitProblem(key, unit), key).toContain('does not fit')
})

it('writes a specification', () => {
  expect(specOf('steering')).toEqual({
    what: 'How far the steering wheel is turned.', unit: '°', units: '° or rad. Without a unit, ° is used.', range: '-540 to 540 °. In some cars up to 780 °.',
    positive: 'To the left. For a signal that is positive to the right, set **Positive steering** to **is to the right**.', zero: 'Straight ahead.', values: undefined,
    use: 'The front wheels in the picture, the steering wheel in the dashboard, and the curves of the path, if nothing else tells them.',
  })
  expect(specOf('function.aeb.state')).toMatchObject({ what: 'Automatic emergency braking. What the function does now.', values: expect.stringMatching(/^Off, unavailable, standby, not active, active, override or fault\./) })
  expect(specOf('front_camera/lane.left.offset')).toMatchObject({ unit: 'm', what: 'Left. Distance from the camera to the line, to the side.' })
  expect(specOf('object.heading').units).toBe('rad or °. Without a unit, rad is used.')
  expect(specOf('speed').units).toBe('km/h, m/s, mph or kn. Without a unit, km/h is used.')
})

it('still finds an input by its usual names', () => {
  expect(usualNames('yaw_rate')).toContain('Gierrate')
  expect(usualNames('front_radar/object.3.distance_x')).toContain('Obj_dx')
})
