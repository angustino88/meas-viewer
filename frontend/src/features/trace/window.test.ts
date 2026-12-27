import { afterAll, beforeEach, expect, it, vi } from 'vitest'
import { useLayout } from '../workspace/shortcuts'
import { changeFilter, changePlace, NO_FILTER, resetTrace, useTrace, useTracePlace } from './state'
import { closeTraceWindow, followInTrace, openTraceWindow, showInTrace, useTraceWindow } from './window'

vi.mock('../../api/client', () => ({ api: {}, ApiError: Error }))

const other = { closed: false, focus: vi.fn(), close: vi.fn(), location: { pathname: 'blank' } }
const open = vi.fn((): typeof other | null => other)

beforeEach(() => {
  vi.stubGlobal('window', { open })
  vi.stubGlobal('screen', { availWidth: 1920, availHeight: 1080 })
  vi.stubGlobal('addEventListener', vi.fn())
  open.mockReset().mockReturnValue(other)
  useTraceWindow.setState({ win: null, ready: false })
  resetTrace()
  useLayout.setState({ bottom: 'diagnostics', tracing: null, notice: null })
})
afterAll(() => { other.closed = true })
/** As the trace does it. */
const arrive = () => { const { tracing } = useLayout.getState(); useTrace.setState({ filter: { ...NO_FILTER, messages: tracing!.messages && { hide: false, keys: tracing!.messages } } }); useLayout.setState({ tracing: null }) }

it('shows frames in the panel, or next to it in the window', () => {
  showInTrace(['1-7E8'], 5)
  expect(useLayout.getState()).toMatchObject({ bottom: 'trace', tracing: { messages: ['1-7E8'], t_ns: 5 } })
  useLayout.setState({ bottom: 'diagnostics' })
  showInTrace(['1-7E8'], 6, true)
  showInTrace(['1-7E8'], 7)
  expect(open).toHaveBeenCalledTimes(1)
  expect(useLayout.getState()).toMatchObject({ bottom: 'diagnostics', tracing: { t_ns: 7 } })
})

it('uses the panel when the browser blocks the window, and says so', () => {
  open.mockReturnValue(null)
  showInTrace(null, 5, true)
  expect(useLayout.getState()).toMatchObject({ bottom: 'trace', notice: expect.stringContaining('blocked') })
})

it('follows the rows of a list until the user has a filter of their own', () => {
  followInTrace(['1-7E8'], 5)
  expect(useLayout.getState().tracing).toBeNull() // there is no window
  showInTrace(['1-7E8'], 5, true)
  arrive()
  followInTrace(['1-7E8'], 6)
  expect(useLayout.getState().tracing).toBeNull() // the probe is enough
  followInTrace(['1-77C'], 7)
  expect(useLayout.getState().tracing).toEqual({ messages: ['1-77C'], t_ns: 7 })
  arrive()
  changeFilter({ search: 'Vehicle*' })
  followInTrace(['1-7E8'], 8)
  expect(useLayout.getState().tracing).toBeNull()
})

it('goes to the same rows out of the page and back', () => {
  changePlace({ middle: 42, open: [7] })
  openTraceWindow()
  expect(useTracePlace.getState().wanted).toMatchObject({ middle: 42, open: [7] })
  useTracePlace.setState({ wanted: null })
  changePlace({ middle: 43 })
  closeTraceWindow()
  expect(useTracePlace.getState().wanted).toMatchObject({ middle: 43 })
  expect(useTraceWindow.getState().win).toBeNull()
  expect(other.close).toHaveBeenCalled()
})
