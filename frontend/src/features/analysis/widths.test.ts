import { beforeEach, expect, it, vi } from 'vitest'
import { dragged, readWidths, resetWidths, useWidths } from './widths'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))
beforeEach(() => useWidths.setState({ widths: {} }))

const columns = [{ title: 'Start', width: '64px' }, { title: 'Service', width: 'minmax(110px, 1fr)' }, { title: 'Request', width: 'minmax(100px, 1fr)' }, { title: 'Response', width: 'minmax(120px, 2fr)' }]
const names = ['t.start', 't.service', 't.request', 't.response']

it('keeps the columns before the one that is dragged, and leaves those after it flexible', () => {
  expect(dragged({}, names, columns, [64, 180.4, 170, 300], 2, 250)).toEqual({ 't.service': 180, 't.request': 250 })
  expect(dragged({}, names, columns, [64, 180, 170, 300], 1, 5)).toEqual({ 't.service': 32 }) // it can still be seen
})

it('reads only widths', () => {
  expect(readWidths({ a: 100, b: '100', c: null, d: 99999 })).toEqual({ a: 100, d: 1600 })
  for (const damaged of [null, 5, 'x', [1]]) expect(readWidths(damaged)).toEqual({})
})

it('resets one table', () => {
  useWidths.setState({ widths: { 'messages.request': 90, 'dtcs.dtc': 200 } })
  resetWidths('messages')
  expect(useWidths.getState().widths).toEqual({ 'dtcs.dtc': 200 })
})
