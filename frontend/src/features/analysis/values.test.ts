import { beforeEach, expect, it } from 'vitest'
import type { Group, SignalInfo } from '../../api/types'
import { useLayout } from '../workspace/shortcuts'
import { applyPanels, capturePanels, parsePanels } from '../workspace/panels'
import { useWorkspace } from '../workspace/store'
import { findValues, useEvents } from './events'
import { barName, closest, formatHz, formatShare, resetValues, shownSignal, useHistogram, useSpectrum, useTable } from './values'

const signal = (id: string) => ({ id, name: `N${id}`, unit: '', kind: 'numeric', value_table: null }) as unknown as SignalInfo
const groups = [{ id: 'g', name: 'G', source: '', sample_count: 5, signals: [signal('a'), signal('b')] }] as unknown as Group[]

beforeEach(() => { resetValues(); useWorkspace.getState().reset(); useLayout.setState({ bottom: null, canLog: false }) })

it('shows the signal chosen in the panel until another one is selected in the graph', () => {
  const free = { signal: null, during: null }
  expect(shownSignal(free, null, [], groups)).toBeNull()
  expect(shownSignal(free, null, ['b', 'a'], groups)?.id).toBe('b')
  expect(shownSignal(free, 'a', ['b', 'a'], groups)?.id).toBe('a')
  expect(shownSignal({ signal: 'b', during: 'a' }, 'a', ['a'], groups)?.id).toBe('b')
  expect(shownSignal({ signal: 'b', during: null }, 'a', ['a'], groups)?.id).toBe('a')
  expect(shownSignal(free, 'of another recording', ['a'], groups)?.id).toBe('a')
})

it('writes shares, bars and frequencies', () => {
  expect([formatShare(1, 3), formatShare(1, 1000), formatShare(1, 1e6), formatShare(0, 5), formatShare(1, 0)]).toEqual(['33.3%', '0.1%', '< 0.01%', '0%', '0%'])
  expect(barName({ low: 1, high: 1 }, { 1: 'On' })).toBe('On')
  expect(barName({ low: 20, high: 25 }, null)).toBe('20 to 25')
  expect([formatHz(0.5), formatHz(1500), formatHz(2.5e6)]).toEqual(['0.5 Hz', '1.5 kHz', '2.5 MHz'])
})

it('finds the closest frequency', () => {
  expect([0, 1.4, 1.6, 9].map((v) => closest([1, 2, 4], v))).toEqual([0, 0, 1, 2])
})

it('searches for the values of a bar', () => {
  findValues(signal('a'), [['<', 0.1], ['>', 20]], 'any')
  expect(useEvents.getState().query).toEqual({ match: 'any', min_duration_ns: 0, conditions: [{ signal_id: 'a', operator: '<', value: 0.1 }, { signal_id: 'a', operator: '>', value: 20 }] })
})

it('saves the choices with a display, by the names of the signals', () => {
  useHistogram.setState({ signal: 'b', range: 'probes', measure: 'samples' })
  useSpectrum.setState({ signal: 'a', smooth: true, log: true })
  useTable.setState({ rowsOf: 'b', changes: true, follow: false })
  useLayout.setState({ bottom: 'spectrum' })
  const saved = JSON.parse(JSON.stringify(capturePanels(groups)))
  expect(JSON.stringify(saved.histogram)).toContain('"Nb"')
  resetValues()
  useLayout.setState({ bottom: null })
  expect(applyPanels(parsePanels(saved), groups)).toEqual([])
  expect(useHistogram.getState()).toEqual({ signal: 'b', during: null, range: 'probes', measure: 'samples' })
  expect(useSpectrum.getState()).toEqual({ signal: 'a', during: null, range: 'view', smooth: true, log: true })
  expect(useTable.getState()).toEqual({ rowsOf: 'b', changes: true, follow: false })
  expect(useLayout.getState().bottom).toBe('spectrum')
})

it('reads damaged choices as the usual ones', () => {
  expect(parsePanels({ histogram: { signal: 5, range: 'x' }, spectrum: {}, table: { rowsOf: 'b' } })).toEqual({
    histogram: { signal: null, range: 'view', measure: 'time' }, spectrum: { signal: null, range: 'view', smooth: false, log: false }, table: { rowsOf: null, changes: false, follow: true },
  })
})
