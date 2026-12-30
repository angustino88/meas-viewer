import { expect, it } from 'vitest'
import type { AnalysisStep } from '../../api/types'
import { counted, reliedOn, sourceOf } from './sources'

const step = (id: string, action: string) => ({ id, action }) as AnalysisStep

it('says where a step has something from', () => {
  expect(['search_knowledge', 'read_ticket', 'other_recordings', 'check_rule', 'find_events', 'check_requirement'].map((action) => sourceOf({ action, title: '' }))).toEqual(['team', 'team', 'others', 'code', 'recording', 'recording'])
  expect(['Search the knowledge', 'Statistics'].map((title) => sourceOf({ title }))).toEqual(['team', 'recording']) // an older answer of the archive
  expect(counted([step('E1', 'read_code'), step('E2', 'statistics'), step('E3', 'find_events')])).toEqual([{ source: 'recording', count: 2 }, { source: 'code', count: 1 }])
})

it('knows the steps that the answer relies on', () => {
  expect([...reliedOn([{ evidence: ['E2'] }], [{ evidence: ['E1', 'E2'] }])]).toEqual(['E2', 'E1'])
})
