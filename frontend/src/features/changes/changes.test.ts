import { expect, it } from 'vitest'
import type { Change, Identifier } from '../../api/types'
import { changeable, describe as say, EMPTY, fit, type Form, formOf, isPossible, listFileName, newName, read, readList, timeText, writeList } from './changes'

const id = (key: string, more: Partial<Identifier> = {}): Identifier => ({ key, channel: 1, can_id: 0x64, extended: false, name: 'EngineStatus', source_address: null, frame_count: 10, pdus: [], ...more })
const KNOWN = [id('1-64'), id('2-65', { channel: 2, can_id: 0x65, name: null })]
const SPEED = { name: 'EngineSpeed', unit: 'rpm', min: 0, max: 16383.75, values: [], role: null, known: false, whole: false }
const form = (more: Partial<Form>): Form => ({ ...EMPTY, message: '1-64', signal: 'EngineSpeed', ...more })
const SET: Change = { kind: 'set', channel: 1, can_id: 0x64, extended: false, message: 'EngineStatus', signal: 'EngineSpeed', value: 1234.5, start_ns: 5e9, end_ns: 6.5e9 }

it('reads what was typed', () => {
  expect(read(form({ value: '1234,5', start: '5', end: '6.5' }), KNOWN, [SPEED])).toEqual(SET)
  expect(read(form({ kind: 'ramp', value: '0', end_value: '−2', signal: 'X' }), KNOWN)).toMatchObject({ value: 0, end_value: -2 })
  expect(read(form({ kind: 'delay', delay: '0.5' }), KNOWN)).toMatchObject({ kind: 'delay', delay_ns: 500_000 })
  expect(read(form({ kind: 'remove' }), KNOWN)).toEqual({ kind: 'remove', channel: 1, can_id: 0x64, extended: false, message: 'EngineStatus' })
})

it('says what is missing', () => {
  expect(read(form({ message: '' }), KNOWN)).toBe('Choose a message.')
  expect(read(form({ signal: '' }), KNOWN)).toBe('Choose a signal.')
  expect(read(form({}), KNOWN)).toBe('Enter a value.')
  expect(read(form({ value: '20000' }), KNOWN, [SPEED])).toBe('EngineSpeed can only have values from 0 to 16383.75 rpm.')
  expect(read(form({ value: '1', start: '7', end: '6' }), KNOWN)).toBe('The end is before the start.')
  expect(read(form({ value: '1', start: 'x' }), KNOWN)).toContain('time in seconds')
  expect(read(form({ kind: 'delay' }), KNOWN)).toBe('Enter the delay in ms.')
})

it('reads a message that is added', () => {
  const added = form({ kind: 'insert', isNew: true, id: '0x18FEF100', extended: true, channel: '2', data: '0x01, a0ff', cycle: '100', start: '1' })
  expect(read(added, KNOWN)).toEqual({ kind: 'insert', channel: 2, can_id: 0x18fef100, extended: true, message: '', data: '01 A0 FF', cycle_ns: 1e8, start_ns: 1e9 })
  expect(read({ ...added, id: 'x' }, KNOWN)).toContain('ID')
  expect(read({ ...added, data: '1' }, KNOWN)).toContain('hex bytes')
  // One frame has no end.
  const once = read({ ...added, cycle: '', end: '9' }, KNOWN) as Change
  expect(once).not.toHaveProperty('end_ns')
  expect(timeText(once)).toBe('at 1 s')
})

it('opens a change again as it was', () => {
  const all: Change[] = [
    SET,
    { ...SET, kind: 'ramp', value: 1, end_value: -3, start_ns: undefined, end_ns: undefined },
    { kind: 'delay', channel: 2, can_id: 0x65, extended: false, message: '', delay_ns: 1_500_000 },
    { kind: 'insert', channel: 3, can_id: 0x7ff, extended: false, message: '', data: '01 02', cycle_ns: 1e7 },
  ]
  for (const c of all) expect(read(formOf(c, KNOWN), KNOWN)).toEqual(JSON.parse(JSON.stringify(c)))
})

it('describes a change in words', () => {
  expect(say(SET)).toBe('EngineSpeed = 1234.5')
  expect(timeText(SET)).toBe('5 s to 6.5 s')
  expect(say({ ...SET, kind: 'add', value: -5 })).toBe('EngineSpeed − 5')
  expect(say({ ...SET, kind: 'delay', delay_ns: 5e7 })).toBe('EngineStatus comes 50 ms later')
  expect(timeText({ ...SET, start_ns: null, end_ns: null })).toBe('Whole recording')
  expect(timeText({ ...SET, end_ns: null })).toBe('5 s to the end')
})

it('saves the list as a file, and reads no other file', () => {
  expect(readList(writeList([SET]))).toEqual([SET])
  expect(readList('{')).toBeNull()
  expect(readList('{"kind":"meas-viewer signals","changes":[]}')).toBeNull()
  expect(readList(writeList([{ ...SET, kind: 'explode' as 'set' }]))).toBeNull()
  expect(listFileName('drive.blf')).toBe('drive_changes.json')
  expect(newName('drive.1.blf')).toBe('drive.1_changed')
  expect(newName('drive.blf', ['drive_changed.asc', 'drive_changed_2.blf'])).toBe('drive_changed_3')
  expect(newName('drive_changed_2.blf', ['drive_changed_2.blf'])).toBe('drive_changed')
})

it('finds the messages in another recording', () => {
  const other = [id('3-64', { channel: 3 })]
  expect(fit([SET], other)[0]!.channel).toBe(3)
  // It is not clear which one is meant.
  const both = [...other, id('4-64', { channel: 4 })]
  expect(isPossible(fit([SET], both)[0]!, both)).toBe(false)
  expect(isPossible({ ...SET, kind: 'insert' }, [])).toBe(true)
})

it('offers only messages on CAN', () => {
  expect(changeable([...KNOWN, id('x', { channel: 1001 }), id('y', { channel: 5000 })]).map((i) => i.key)).toEqual(['1-64', '2-65'])
})
