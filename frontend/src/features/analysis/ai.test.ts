import { expect, it, vi } from 'vitest'
import { api } from '../../api/client'
import type { AiSuggestion, VehicleOptions } from '../../api/types'
import { askAi, askInputs, itemsOf, labelOf, missedOf, type Said, setAiWhere, suggestedBy, withAi, withInputs } from './ai'
import type { Item } from '../workspace/rows'
import type { Ask, Question } from './manySearch'

const signal = (name: string): AiSuggestion => ({ id: name, name, group: 'M', source: 'CAN 1', unit: '', value_table: null, factor: 1, offset: 0, states: {}, note: null, why: `because ${name}` })
const ask = (key: string, recording: string, at = 0, names: string[] = [], likely = false) =>
  ({ key, signal: at, likely, suggestions: names.map(signal), rows: [{ id: recording }] }) as unknown as Ask
const said = (...names: string[]): Said => ({ found: names.map(signal), listed: 5, of: 5 })
const names = (x: Ask) => x.suggestions.map((s) => s.name)

it('puts the signals of the AI first, but not before a likely one', () => {
  const weak = withAi(ask('a', 'r', 0, ['X', 'PsiPunkt']), said('PsiPunkt', 'Y'))
  expect(names(weak)).toEqual(['PsiPunkt', 'Y', 'X'])
  expect(weak.likely).toBe(false) // so it is not chosen by itself
  expect(names(withAi(ask('a', 'r', 0, ['YawRate'], true), said('PsiPunkt')))).toEqual(['YawRate', 'PsiPunkt'])
  const none = ask('a', 'r')
  expect(withAi(none, said())).toBe(none)
  expect(withAi(none, undefined)).toBe(none)
})

it('knows who has suggested the answer that was chosen', () => {
  const one = ask('a', 'r', 0, ['Known', 'Alike'])
  one.suggestions[0]!.people = 2
  const by = (name: string) => suggestedBy(one, said('PsiPunkt', 'Alike'), signal(name))
  expect(['Known', 'Alike', 'PsiPunkt', 'ByHand'].map(by)).toEqual(['memory', 'name', 'ai', null])
  expect(suggestedBy(undefined, undefined, signal('x'))).toBeNull()
})

it('asks once for each recording, and keeps what is known when a later one fails', async () => {
  const wanted = (name: string) => ({ name, group: 'M', source: 'CAN 1', unit: '', texts: null })
  const question = { signals: [wanted('YawRate'), wanted('Speed')], conditions: [], match: 'all', least_ns: 0, also: [], most: 20 } as Question
  const call = vi.spyOn(api, 'aiSignals').mockResolvedValueOnce({ suggestions: [[signal('v')], []], listed: 9, of: 9 }).mockRejectedValueOnce(new Error('The AI cannot be reached.'))
  const known: Record<string, Said> = {}
  setAiWhere('-Diag*')
  await expect(askAi([ask('a', 'r1', 1), ask('b', 'r2', 0), ask('c', 'r1', 0)], question, (x) => Object.assign(known, x))).rejects.toThrow('reached')
  expect(call.mock.calls.map(([id, signals, where]) => [id, signals.map((x) => x.name), where])).toEqual([['r1', ['Speed', 'YawRate'], '-Diag*'], ['r2', ['YawRate'], '-Diag*']])
  expect(Object.keys(known)).toEqual(['a', 'c'])
  expect(known.a!.found[0]!.name).toBe('v')
})

it('keeps the inputs of the car when the second question fails', async () => {
  const found = { signals: { speed: 'v' }, found: [{ input: 'speed', name: 'V', count: 1 }], listed: 4, of: 4 }
  const call = vi.spyOn(api, 'aiVehicle').mockResolvedValueOnce(found).mockRejectedValueOnce(new Error('too long'))
  const onFound = vi.fn()
  setAiWhere('ESP*')
  await expect(askInputs('m', { gear: 'g' }, onFound)).rejects.toThrow('too long')
  expect(call.mock.calls).toEqual([['m', 'car', { gear: 'g' }, 'ESP*'], ['m', 'around', { gear: 'g', speed: 'v' }, 'ESP*']])
  expect(onFound.mock.calls).toEqual([[found]])
})

it('does not take the signals of the car for missed ones', async () => {
  const input = (name: string) => ({ input: name, name, count: 1 })
  vi.spyOn(api, 'aiVehicle').mockResolvedValueOnce({ signals: { speed: 'v' }, found: [input('speed')], listed: 36, of: 36 })
    .mockResolvedValueOnce({ signals: { 'object.1.type': 't' }, found: [input('object.1.type')], listed: 35, of: 35 })
  const onFound = vi.fn()
  await askInputs('m', {}, onFound)
  const both = onFound.mock.lastCall![0]
  expect(both).toMatchObject({ signals: { speed: 'v', 'object.1.type': 't' }, found: [input('speed'), input('object.1.type')] })
  expect(missedOf(both)).toBeNull()
})

it('only fills inputs that are empty', () => {
  const current = { signals: { speed: 'mine' }, adjust: { speed: { factor: 2, offset: 0, unit: '', values: {} } }, options: {} as VehicleOptions }
  const draft = withInputs(current, { signals: { speed: 'other', yaw_rate: 'y' }, found: [], listed: 1, of: 1 })
  expect(draft).toEqual({ ...current, signals: { speed: 'mine', yaw_rate: 'y' } })
})

it('says what was found as in the list', () => {
  expect(labelOf('steering')).toBe('Steering wheel')
  expect(labelOf('object.{n}.distance_x')).toBe('Other road users: Distance ahead')
  expect(labelOf('object.id')).toBe('Other road users: ID')
  expect(labelOf('lane.left.c0')).toBe('Lane lines and road edges, left: c0')
  expect(labelOf('limit.value')).toBe('Speed limit: Speed limit')
  expect(missedOf({ listed: 5, of: 5 })).toBeNull()
  expect(missedOf({ listed: 0, of: 0 })).toContain('Look only in')
  expect(missedOf({ listed: 900, of: 45000 })).toMatch(/all 45,000 signals.* the 900 that fit best/)
})

it('shows the signals of the list that the AI has found, the best first', () => {
  const items = ['a', 'b', 'c'].map((id) => ({ signal: { id } }) as unknown as Item)
  const found = (id: string) => ({ id, name: id, group: 'M', source: '', unit: '', why: `is ${id}`, alike: 1 })
  expect(itemsOf([found('c'), found('gone'), found('a')], items).map((x) => [x.item.signal.id, x.why])).toEqual([['c', 'is c'], ['a', 'is a']])
  expect(itemsOf([], items)).toEqual([])
})
