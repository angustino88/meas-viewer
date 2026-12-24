import { expect, it } from 'vitest'
import { createSearch, openEnds, type SearchOptions } from './search'
import wildcards from './wildcards.fixture.json'

const names = ['EngineSpeed', 'VehicleSpeed', 'Engine_Torque', 'ABS_Wheel1', 'ABS_Wheel12']
const find = (text: string, options: Partial<SearchOptions> = {}, list = names) => {
  const { test } = createSearch(text, { mode: 'words', matchCase: false, comments: false, ...options })
  return list.filter((name) => test({ name, context: 'Chassis 10ms', comment: name === 'ABS_Wheel1' ? 'Front left\nin km/h' : '' }))
}

it('finds words in any order, also in the group', () => {
  expect(find('speed eng')).toEqual(['EngineSpeed'])
  expect(find('chassis torque')).toEqual(['Engine_Torque'])
  expect(find('^engine')).toEqual([])
  expect(find('  ')).toEqual(names)
})

it('finds "*Dem*" in every mode, also with spaces', () => {
  const list = ['_Dem_ABCD_', '_Dem_AllEventsState._106_', 'Debug_Level', '_Nvm_Data']
  for (const mode of ['words', 'wildcards', 'regex'] as const) {
    const found = (text: string) => find(text, { mode }, list)
    expect(found('*Dem*'), mode).toEqual(['_Dem_ABCD_', '_Dem_AllEventsState._106_'])
    expect(found('* Dem  *'), mode).toEqual(found('*Dem*'))
    expect(found('*dem*abcd*'), mode).toEqual(['_Dem_ABCD_'])
    expect(find('*dem*', { mode, matchCase: true }, list), mode).toEqual([])
  }
  const words = (text: string) => find(text, {}, list)
  expect(words('_Dem*')).toEqual(['_Dem_ABCD_', '_Dem_AllEventsState._106_'])
  expect(words('Dem*')).toEqual([]) // starts with
  expect(words('106 *Dem*')).toEqual(['_Dem_AllEventsState._106_']) // together with a word
})

it('finds names by a regular expression', () => {
  const regex = (text: string) => find(text, { mode: 'regex' })
  expect(regex('^engine')).toEqual(['EngineSpeed', 'Engine_Torque'])
  expect(regex('speed$')).toEqual(['EngineSpeed', 'VehicleSpeed'])
  expect(regex('wheel\\d$')).toEqual(['ABS_Wheel1'])
  expect(regex('^(vehicle|abs).*(speed|2)$')).toEqual(['VehicleSpeed', 'ABS_Wheel12'])
  expect(regex('chassis')).toEqual([]) // the name only
})

it('takes wildcards for what they are, also as a regular expression', () => {
  const list = ['_Dem_AllEventsState._106_', 'x_dem', 'Dem.a', 'Debug', 'Nvm']
  const regex = (text: string) => find(text, { mode: 'regex' }, list)
  expect(regex('*Dem*')).toEqual(['_Dem_AllEventsState._106_', 'x_dem', 'Dem.a'])
  expect(regex('*Dem.*')).toEqual(regex('*Dem*'))
  expect(regex(' *dem')).toEqual(['x_dem'])
  expect(regex('*')).toEqual(list) // still typing
  expect(regex('.*Dem.*')).toEqual(regex('*Dem*'))
  const options = { mode: 'regex', matchCase: false, comments: false } as const
  expect(createSearch('*Dem*', options)).toMatchObject({ error: null, wildcards: true })
  expect(createSearch('.*Dem.*', options).wildcards).toBe(false)
  expect(createSearch('*(Dem|Nvm)', options).error).toBe('Not a valid regular expression: Nothing to repeat. For any text, write .* instead of *')
})

it('understands wildcards as CANape describes them', () => {
  const list = ['cyc', 'xcyc', 'cycx', 'xcycx', 'cac', 'xcac', 'cacx', 'xxcyc']
  const found = (text: string) => find(text, { mode: 'wildcards' }, list)
  expect(found('cyc')).toEqual(['cyc', 'xcyc', 'cycx', 'xcycx', 'xxcyc']) // contains
  expect(found('cyc*')).toEqual(['cyc', 'cycx']) // starts with
  expect(found('*cyc')).toEqual(['cyc', 'xcyc', 'xxcyc']) // ends with
  expect(found('c?c')).toEqual(['cyc', 'cycx', 'cac', 'cacx']) // starts with
  expect(found('*c?c')).toEqual(list) // contains
  expect(found('?cyc')).toEqual(['xcyc', 'xcycx']) // starts with one character and cyc
  expect(found('*?cyc')).toEqual(['xcyc', 'xcycx', 'xxcyc'])
  expect(found('cyc?')).toEqual(['cycx'])
  expect(found('*cyc?')).toEqual(['cycx', 'xcycx'])
  expect(found('x*c')).toEqual(['xcyc', 'xcac', 'xxcyc'])
  expect(find('Wheel[1].x', { mode: 'wildcards' }, ['Wheel[1].x', 'Wheel1ax'])).toEqual(['Wheel[1].x']) // nothing else is special
})

it('can match case and search the comments', () => {
  expect(find('speed', { matchCase: true })).toEqual([])
  expect(find('^engine', { mode: 'regex', matchCase: true })).toEqual([])
  expect(find('Eng*', { mode: 'wildcards', matchCase: true })).toEqual(['EngineSpeed', 'Engine_Torque'])
  expect(find('front')).toEqual([])
  for (const [mode, text] of [['words', 'left front'], ['wildcards', 'front*km/h'], ['regex', '^front']] as const) expect(find(text, { mode, comments: true }), mode).toEqual(['ABS_Wheel1'])
})

it('says why a regular expression is not valid, and finds nothing', () => {
  const search = createSearch('wheel(', { mode: 'regex', matchCase: false, comments: false })
  expect(search.error).toBe('Not a valid regular expression: Unterminated group')
  expect(names.some((name) => search.test({ name }))).toBe(false)
  for (const mode of ['words', 'wildcards'] as const) expect(createSearch('wheel(', { mode, matchCase: false, comments: false }).error).toBeNull()
})

it('can open both ends of wildcards', () => {
  expect(openEnds('*dem*all*e', 'wildcards')).toBe('*dem*all*e*')
  expect(openEnds('dem all*', 'wildcards')).toBe('*dem all*')
  expect(openEnds('core0  *dem*e', 'words')).toBe('core0 *dem*e*')
})

it('understands wildcards as the server does, for a search over all signals with such a name', () => {
  for (const { typed, fits, not } of wildcards) {
    const { test } = createSearch(typed, { mode: 'wildcards', matchCase: false, comments: false })
    expect([typed, fits.filter((name) => !test({ name })), not.filter((name) => test({ name }))]).toEqual([typed, [], []])
  }
})
