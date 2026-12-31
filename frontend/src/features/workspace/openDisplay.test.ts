import { beforeEach, expect, it } from 'vitest'
import type { Group, SavedDisplay, SignalInfo } from '../../api/types'
import { resetDiagnostics, useDiagnostics } from '../analysis/diagnostics'
import { capture } from './display'
import { openDisplay, openStandard } from './openDisplay'
import { openRecording } from './shortcuts'
import { useWorkspace } from './store'

const groups = [{ id: 'g', name: 'Engine', kind: 'can', source: '', sample_count: 1, state: 'READY', signals: [{ id: 's', name: 'Speed', unit: '', kind: 'numeric', discrete: false, value_table: null, formula: null, inputs: null } as unknown as SignalInfo] } as unknown as Group]
const LINKS = '1-7E0.1-7E8'
const saved = () => ({ id: 'd', name: 'Usual', standard: true, content: { ...capture(useWorkspace.getState(), groups), panels: { diagnostics: { view: 'dtcs', search: '', links: LINKS } } } }) as unknown as SavedDisplay

beforeEach(() => { useWorkspace.getState().reset(); openRecording('m', true); resetDiagnostics() })

it('takes the identifiers of the diagnostics only from a display that somebody opens', async () => {
  expect(await openStandard([saved()], 'm', groups, false, () => false)).toBe(true)
  expect(useDiagnostics.getState()).toMatchObject({ view: 'dtcs', links: '' })
  await openDisplay(saved(), 'm', groups, false)
  expect(useDiagnostics.getState().links).toBe(LINKS)
})
