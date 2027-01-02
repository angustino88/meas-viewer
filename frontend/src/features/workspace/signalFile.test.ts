import { beforeEach, expect, it, vi } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { queryClient } from '../../api/queryClient'
import { openRecording, useLayout } from './shortcuts'
import { findNames, importSignals, readLines, signalFileName, writeSignals } from './signalFile'
import { useWorkspace } from './store'

const saveComputed = vi.hoisted(() => vi.fn())
const channels = vi.hoisted(() => vi.fn())
vi.mock('../../api/client', () => ({ api: { saveComputed, channels } }))

const signal = (id: string, name: string, more: Partial<SignalInfo> = {}) => ({ id, name, unit: 'V', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null, ...more }) as unknown as SignalInfo
const group = (id: string, name: string, signals: SignalInfo[], more: Partial<Group> = {}) => ({ id, name, kind: 'native', source: '', sample_count: 10, state: 'READY', signals, ...more }) as Group
/** The same signals in two recordings. The IDs are always different. */
const recording = (n: string) => [
  group(`${n}g1`, 'Engine', [signal(`${n}a`, 'Speed'), signal(`${n}b`, 'Torque'), signal(`${n}x`, 'CRC')]),
  group(`${n}g2`, 'Brake', [signal(`${n}c`, 'Pressure'), signal(`${n}y`, 'CRC')]),
]
const withPower = (n: string) => [...recording(n), group(`${n}g3`, 'Power', [signal(`${n}p`, 'Power', { formula: 'n * m', inputs: { n: `${n}a`, m: `${n}b` } })], { kind: 'computed' })]
const state = () => useWorkspace.getState()
const names = () => state().panes.map((p) => p.signals.map((id) => state().signals[id]!.name))
const file = (text: string, name = 'list.json') => ({ name, size: text.length, text: async () => text })
function open(id: string, groups: Group[]) {
  state().reset()
  state().setDuration(1000)
  openRecording(id, false)
  queryClient.setQueryData(['channels', id], groups)
}
const add = (groups: Group[], g: number, i: number) => state().add(groups[g]!.signals[i]!, groups[g]!)

beforeEach(() => {
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => {}, removeItem: () => {} })
  saveComputed.mockReset()
  channels.mockReset()
})

it('exports the selected signals, and adds them to the graph of another recording', async () => {
  const [one, two] = [recording('1'), recording('2')]
  open('one', one)
  add(one, 0, 0); add(one, 0, 1); add(one, 1, 0)
  state().setStyle(['1c'], { color: 5, width: 3 })
  const text = writeSignals(['1b', '1c'], one, [])
  expect(text).not.toContain('Speed')

  open('two', two)
  add(two, 0, 0)
  useWorkspace.setState({ yAxis: false })
  await importSignals('two', file(text), true)
  expect(names()).toEqual([['Speed'], ['Torque'], ['Pressure']]) // what was there stays
  expect(state().signals['2c']).toMatchObject({ color: 5, style: { width: 3 } })
  expect(state().yAxis).toBe(false)
  expect(useLayout.getState()).toMatchObject({ toast: '2 signals added to the graph.', notice: null })
  await importSignals('two', file(text), true)
  expect(names()).toHaveLength(3)
  expect(useLayout.getState().toast).toMatch(/already/)
})

it('does not give two signals the same color', async () => {
  const [one, two] = [recording('1'), recording('2')]
  open('one', one)
  add(one, 0, 1)
  const text = writeSignals(['1b'], one, [])
  open('two', two)
  add(two, 0, 0)
  expect(JSON.parse(text).panes[0].signals[0].color).toBe(state().signals['2a']!.color)
  await importSignals('two', file(text), true)
  expect(state().signals['2b']!.color).not.toBe(state().signals['2a']!.color)
})

it('takes formulas with it, but only the owner can create them', async () => {
  const groups = withPower('1')
  open('one', groups)
  add(groups, 2, 0); add(groups, 1, 0)
  const text = writeSignals(['1p'], groups, [])
  expect(JSON.parse(writeSignals(['1c'], groups, [])).computed).toEqual([])

  open('two', recording('2'))
  await importSignals('two', file(text), false)
  expect(saveComputed).not.toHaveBeenCalled()
  expect(useLayout.getState().notice).toBe('No signal was added. Not in this recording: Power.')
  saveComputed.mockResolvedValue({})
  channels.mockResolvedValue(withPower('2'))
  await importSignals('two', file(text), true)
  expect(saveComputed).toHaveBeenCalledExactlyOnceWith('two', { name: 'Power', unit: 'V', formula: 'n * m', inputs: { n: '2a', m: '2b' } })
  expect(names()).toEqual([['Power']])
})

it('forgets the letter of a compared recording', () => {
  const [one, two] = [recording('1'), recording('2')]
  open('one', one)
  state().compare({ id: 'two', filename: 'b.mf4', start_time_ns: null, canLog: false, frames: false, duration: 1000 }, 0)
  state().add(two[0]!.signals[0]!, two[0]!, undefined, 'two')
  const saved = JSON.parse(writeSignals(['2a'], one, [{ recording: 'two', letter: 'B', groups: two }]))
  expect(saved.panes[0].signals).toMatchObject([{ name: 'Speed', group: 'Engine' }])
  expect(saved.panes[0].signals[0]).not.toHaveProperty('recording')
})

it('reads a plain list of names', async () => {
  expect(readLines('# mine\r\nSpeed\r\n\r\nSpeed\r\n Torque ')).toEqual(['Speed', 'Torque'])
  const groups = recording('1')
  expect(findNames(['Speed;rpm', '"Torque",x', 'CRC', 'Brake.CRC', 'Nothing'], groups)).toMatchObject({ found: [{ signal: { id: '1a' } }, { signal: { id: '1b' } }, { signal: { id: '1y' } }], unclear: ['CRC'], missing: ['Nothing'] })
  open('one', groups)
  await importSignals('one', file('\uFEFFSpeed\nCRC\nNothing\n', 'list.txt'), true)
  expect(names()).toEqual([['Speed']])
  expect(useLayout.getState().notice).toBe('1 signal added to the graph. Not in this recording: Nothing. In several messages: CRC. Write them as Message.Signal.')
})

it('says that a file is not a signal list', async () => {
  open('one', recording('1'))
  for (const bad of ['', '{"version": 2}', '{ damaged', 'MDF \0\0']) await expect(importSignals('one', file(bad), true)).rejects.toThrow(/not a signal list/)
  await expect(importSignals('one', { ...file('Speed'), size: 1e9 }, true)).rejects.toThrow(/not a signal list/)
  expect(names()).toEqual([])
})

it('asks for the DBC file first', async () => {
  open('one', [])
  await expect(importSignals('one', file('Speed'), true)).rejects.toThrow(/attach its DBC or ARXML file first/)
})

it('names the file after the recording', () => expect(signalFileName('drive.1.blf')).toBe('drive.1_signals.json'))
