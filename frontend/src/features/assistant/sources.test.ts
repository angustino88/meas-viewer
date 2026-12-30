import { expect, it } from 'vitest'
import type { AnalysisStep } from '../../api/types'
import { axisOf, counted, reliedOn, sourceOf, withTimes } from './sources'

const s = 1e9
const step = (id: string, action: string, ...times: [number, number][]) => ({ id, action, ranges: times.map(([a, b]) => ({ start_ns: a * s, end_ns: b * s })) }) as AnalysisStep

it('says where a step has something from', () => {
  expect(['search_knowledge', 'read_ticket', 'other_recordings', 'check_rule', 'find_events', 'check_requirement'].map((action) => sourceOf({ action, title: '' }))).toEqual(['team', 'team', 'others', 'code', 'recording', 'recording'])
  expect(['Search the knowledge', 'Statistics'].map((title) => sourceOf({ title }))).toEqual(['team', 'recording']) // an older answer of the archive
  expect(counted([step('E1', 'read_code'), step('E2', 'statistics'), step('E3', 'find_events')])).toEqual([{ source: 'recording', count: 2 }, { source: 'code', count: 1 }])
})

it('shows the times of the steps that a cause relies on', () => {
  const steps = [step('E1', 'find_events', [1, 2]), step('E2', 'find_events', [3, 4]), step('E3', 'search_knowledge')]
  expect(withTimes(steps, [{ evidence: ['E2', 'E3', 'E9'] }]).map((x) => x.id)).toEqual(['E2'])
  expect([...reliedOn([{ evidence: ['E2'] }], [{ evidence: ['E1', 'E2'] }])]).toEqual(['E2', 'E1'])
})

it('has an axis with round numbers around all of them', () => {
  const { start, end, ticks, digits } = axisOf(step('E1', '', [66.45, 66.6], [67, 67.2]).ranges)
  expect(start / s).toBeCloseTo(66.36)
  expect(end / s).toBeCloseTo(67.29)
  expect(ticks.map((t) => (t / s).toFixed(digits))).toEqual(['66.4', '66.6', '66.8', '67.0', '67.2'])
  const moment = axisOf([{ start_ns: 0, end_ns: 0 }])
  expect([moment.start, moment.end > 0, moment.ticks.length > 1]).toEqual([0, true, true]) // one moment at the very beginning
})
