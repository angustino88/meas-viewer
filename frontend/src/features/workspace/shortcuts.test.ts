import { beforeEach, expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { currentY } from '../graph/scales'
import { commandFor, run, SHORTCUTS, useLayout } from './shortcuts'
import { useWorkspace } from './store'

const signals = Array.from({ length: 100 }, (_, i) => ({ id: `s${i}`, name: `S${i}`, unit: i < 50 ? 'V' : 'A', discrete: false, value_table: null }) as unknown as SignalInfo)
const group = { id: 'g', name: 'G', signals } as unknown as Group
const state = () => useWorkspace.getState()

/** "ctrl+shift+ArrowLeft", as the browser reports it. */
function press(keys: string) {
  const parts = keys.split('+')
  const event = { key: parts.at(-1)!, ctrlKey: parts.includes('ctrl'), altKey: parts.includes('alt'), shiftKey: parts.includes('shift') }
  const command = commandFor(event)
  command?.run(state())
  return command?.label
}
let lane = ''

beforeEach(() => {
  state().reset()
  state().setDuration(1_000_000)
  state().addMany(signals.map((signal) => ({ signal, group })))
  lane = state().panes[0]!.id
  currentY.clear()
  currentY.set(`${lane}|unit:V`, [0, 100])
  currentY.set(`${lane}|unit:A`, [-10, 10])
})

it('uses every key only once', () => {
  const keys = Object.values(SHORTCUTS).flatMap((g) => Object.values(g).flatMap((c) => [...c.keys]))
  expect(new Set(keys).size).toBe(keys.length)
  const names = Object.values(SHORTCUTS).flatMap((g) => Object.keys(g))
  expect(new Set(names).size).toBe(names.length)
})

it('has the keys of the Graphic Window in CANape', () => {
  const expected = {
    f: 'Fit signals', b: 'Stack signals on top of each other', k: 'Save this scaling as home', h: 'Go to the home scaling',
    x: 'X mode: the time only', y: 'Y mode: the Y axes only', z: 'XY mode: both', o: 'Single-signal mode: selected signals',
    a: 'Multi-signal mode: all signals', e: 'Zoom in', d: 'Zoom out', Backspace: 'Undo zoom', 'shift+Backspace': 'Back to the original scaling',
    'shift+ArrowUp': 'Move the signals up', '.': 'P1 on or off', ',': 'P1 and P2 on or off', 'ctrl+ArrowLeft': 'Move P1 left',
    'shift+ArrowRight': 'Move P2 right', 'ctrl+shift+ArrowLeft': 'Move P1 and P2 left', 'ctrl+alt+ArrowLeft': 'Move P1 ten steps left',
    'shift+F': 'Fit to the time between P1 and P2', 'ctrl+a': 'Select all signals',
    r: 'Round the Y axis limits', t: 'Enter the time axis limits', m: 'Sample points of the selected signals on or off', g: 'Show or hide the grid', v: 'Show or hide the Y axes',
    ' ': 'Hide or show the selected signals', '-': 'Show only the selected signals', 'shift+_': 'Only the selected signals in color', F1: 'Help',
  }
  for (const [keys, label] of Object.entries(expected)) expect(press(keys), keys).toBe(label)
})

it('goes to the data of the selected signals, or of all', () => {
  const second = 10 ** 9
  state().setDuration(6000 * second)
  state().setSpans({ s0: { start: 0, end: 100 * second }, s1: { start: 5000 * second, end: 5100 * second } })
  state().select('s1')
  press('shift+G')
  expect(state().view).toEqual({ start: 4998 * second, end: 5102 * second })
  state().select(null)
  press('shift+G')
  const both = { start: 0, end: 5304 * second } // with all the room at the end, because nothing is before the start
  expect(state().view).toEqual(both)
  state().select('s2') // not read yet
  press('shift+G')
  expect(state().view).toEqual(both)
})

it('opens the signal properties with the key of CANape', () => {
  expect(commandFor({ key: 'Enter', ctrlKey: false, altKey: true, shiftKey: false })?.label).toBe('Properties of the selected signals')
})

it('needs Shift only where a command asks for it, and leaves browser keys alone', () => {
  expect(press('shift+?')).toBe('Help')
  expect(press('shift+D')).toBe('Zoom out')
  expect(press('shift+>')).toBe('Probe to the next sample')
  for (const keys of ['ctrl+f', 'ctrl+t', 'ctrl+r', 'ctrl+c', 'alt+ArrowLeft', 'q', 'shift+PageUp']) expect(press(keys), keys).toBeUndefined()
})

it('zooms only the axes of the chosen mode', () => {
  press('x'); press('e')
  expect(state().view).toEqual({ start: 250_000, end: 750_000 })
  expect(state().yRanges).toEqual({})
  press('y'); press('e')
  expect(state().view).toEqual({ start: 250_000, end: 750_000 })
  expect(state().yRanges).toEqual({ [`${lane}|unit:V`]: [25, 75], [`${lane}|unit:A`]: [-5, 5] })
  press('f') // Y mode: the time stays
  expect(state().view).toEqual({ start: 250_000, end: 750_000 })
  expect(state().yRanges).toEqual({})
  press('z'); press('d'); press('f')
  expect(state().view).toEqual({ start: 0, end: 1_000_000 })
})

it('changes only the selected signals in single-signal mode', () => {
  press('y'); press('o') // selects the first one, because none was selected
  expect(state().active).toBe('s0')
  press('shift+ArrowUp')
  expect(state().yRanges).toEqual({ [`${lane}|unit:V`]: [-10, 90] })
  press('a'); press('shift+ArrowUp')
  expect(Object.keys(state().yRanges)).toHaveLength(2)
  press('f')
  expect(state().yRanges).toEqual({})
})

it('stacks all or the selected signals, and undoes it', () => {
  press('b')
  expect(state().bands[lane]).toHaveLength(100)
  press('f')
  expect(state().bands).toEqual({})
  state().select('s1'); state().select('s7', true); state().select('s60', true)
  press('o'); press('b')
  expect(state().bands[lane]).toEqual(['s1', 's7', 's60'])
  press('Backspace')
  expect(state().bands).toEqual({})
})

it('saves and restores home, and undoes several steps', () => {
  press('e'); press('k'); press('shift+Backspace')
  expect(state().view).toEqual({ start: 0, end: 1_000_000 })
  press('h')
  expect(state().view).toEqual({ start: 250_000, end: 750_000 })
  expect(state().yRanges[`${lane}|unit:V`]).toEqual([25, 75])
  press('Backspace'); press('Backspace'); press('Backspace')
  expect(state().view).toEqual({ start: 0, end: 1_000_000 })
  expect(state().yRanges).toEqual({})
})

it('moves the cursors separately and together', () => {
  state().setProbeCount(2)
  expect(state().probes).toEqual({ p1: 250_000, p2: 750_000 })
  press('ctrl+ArrowRight'); press('shift+ArrowLeft'); press('ctrl+alt+ArrowRight')
  expect(state().probes).toEqual({ p1: 261_000, p2: 749_000 })
  press('ctrl+Home'); press('shift+End')
  expect(state().probes).toEqual({ p1: 0, p2: 1_000_000 })
  press('ctrl+shift+ArrowRight') // P2 is at the end, so neither moves
  expect(state().probes).toEqual({ p1: 0, p2: 1_000_000 })
})

it('switches P1, or P1 and P2, on and off with the keys of CANape', () => {
  const count = (keys: string) => { press(keys); return state().probeCount }
  expect(state().probeCount).toBe(1) // a new recording has one
  expect([count(','), count(','), count(',')]).toEqual([2, 0, 2])
  expect([count('.'), count('.'), count('.')]).toEqual([1, 0, 1])
  expect([count(','), count('.')]).toEqual([2, 1]) // from one directly to the other
  expect(state()).toMatchObject({ activeProbe: 'p1', probes: { p1: 250_000, p2: 750_000 } })
})

it('moves only probes that are on', () => {
  state().setProbeCount(2)
  const all = ['ctrl+ArrowRight', 'ctrl+alt+ArrowRight', 'shift+ArrowRight', 'alt+shift+ArrowRight', 'ctrl+shift+ArrowRight', 'ctrl+Home', 'ctrl+End', 'shift+Home', 'shift+End', 'c', 'i']
  const before = { probes: state().probes, view: state().view }
  press(',')
  all.forEach(press)
  expect(state()).toMatchObject({ probeCount: 0, ...before })
  press('.')
  all.filter((keys) => !keys.startsWith('ctrl+') || keys.includes('shift')).filter((keys) => keys !== 'c').forEach(press)
  expect(state()).toMatchObject({ probeCount: 1, ...before })
  press('ctrl+ArrowRight')
  expect(state()).toMatchObject({ probeCount: 1, probes: { p1: 251_000, p2: 750_000 } })
})

it('shows probes in the view when they are switched on', () => {
  state().setProbeCount(2)
  press(',')
  state().setView({ start: 200_000, end: 400_000 })
  press(',') // P1 is in the left half, so P2 comes to the right one
  expect(state()).toMatchObject({ probeCount: 2, probes: { p1: 250_000, p2: 350_000 } })
  press(',')
  state().setView({ start: 600_000, end: 1_000_000 })
  press(',')
  expect(state()).toMatchObject({ probeCount: 2, probes: { p1: 700_000, p2: 900_000 } })
  state().setView({ start: 0, end: 200_000 })
  press('.')
  expect(state()).toMatchObject({ probeCount: 1, probes: { p1: 100_000 } })
})

it('selects, sorts, hides and removes signals', () => {
  press('o'); press('Tab'); press('Tab'); press('shift+Tab')
  expect(state().selected).toEqual(['s1'])
  press('alt+ArrowUp')
  expect(state().panes[0]!.signals.slice(0, 2)).toEqual(['s1', 's0'])
  state().selectTo('s2') // from s1 over s0 to s2, in the order of the legend
  expect(state().selected).toEqual(['s1', 's0', 's2'])
  press(' ')
  expect(Object.values(state().signals).filter((s) => !s.visible)).toHaveLength(3)
  press('Delete')
  expect(Object.keys(state().signals)).toHaveLength(97)
  expect(state().selected).toEqual([])
  press('-')
  expect([state().show, state().selected.length]).toEqual(['only', 1])
  press('-')
  expect(state().show).toBe('all')
  press('shift+Delete')
  expect(state().panes).toEqual([])
})

it('opens the help before the length of the recording is known', () => {
  state().reset()
  useLayout.setState({ help: false })
  run('zoomIn') // nothing to zoom yet
  run('help')
  expect(useLayout.getState().help).toBe(true)
  run('help')
  expect(useLayout.getState().help).toBe(false)
})

it('selects all signals, and inverts the selection', () => {
  state().select('s1')
  press('ctrl+a')
  expect([state().selected.length, state().active, state().single]).toEqual([100, 's1', true])
  press('shift+T')
  expect([state().selected, state().active]).toEqual([[], null])
  state().select('s0')
  press('shift+T')
  expect([state().selected.length, state().selected.includes('s0'), state().active]).toEqual([99, false, 's1'])
})

it('fits to the time between the probes, as the axis mode says', () => {
  const yRanges = { [`${lane}|unit:V`]: [1, 2] as [number, number] }
  state().setProbe('p1', 700_000)
  state().setProbe('p2', 300_000)
  useWorkspace.setState({ yRanges })
  press('x')
  press('shift+F')
  expect([state().view, state().yRanges]).toEqual([{ start: 280_000, end: 720_000 }, yRanges])
  press('z')
  press('shift+F')
  expect(state().yRanges).toEqual({})
  state().fit()
  press('.') // P2 is off
  press('shift+F')
  expect(state().view).toEqual({ start: 0, end: 1_000_000 })
})
