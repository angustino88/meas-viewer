import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const settings = vi.hoisted(() => vi.fn())
const saveSetting = vi.hoisted(() => vi.fn())
vi.mock('../api/client', () => ({ api: { settings, saveSetting } }))

let store: Map<string, string>
beforeEach(() => {
  store = new Map()
  vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) })
  vi.useFakeTimers()
  vi.resetModules()
  settings.mockReset().mockResolvedValue({})
  saveSetting.mockReset().mockResolvedValue(undefined)
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })
const load = () => import('./settings')

it('takes over what the server has, and tells who uses it', async () => {
  const s = await load()
  const apply = vi.fn()
  s.onSetting('trace-columns', apply)
  store.set('trace-columns', '["id"]')
  settings.mockResolvedValue({ 'trace-columns': ['id', 'data'] })
  await s.loadSettings('ann')
  expect(s.readSetting('trace-columns')).toEqual(['id', 'data'])
  await s.loadSettings('ann') // nothing new
  expect(apply).toHaveBeenCalledTimes(1)
  expect(saveSetting).not.toHaveBeenCalled()
})

it('sends what this browser had before, once', async () => {
  const s = await load()
  store.set('bus-missing-frames', '5')
  await s.loadSettings('ann')
  await vi.runAllTimersAsync()
  expect(saveSetting).toHaveBeenCalledExactlyOnceWith('bus-missing-frames', 5, false)
})

it('never takes over the settings of somebody else', async () => {
  const s = await load()
  const apply = vi.fn()
  s.onSetting('search', apply)
  store.set('search', '{"mode":"regex"}').set('settings-user', 'ann')
  await s.loadSettings('bob')
  await vi.runAllTimersAsync()
  expect(saveSetting).not.toHaveBeenCalled()
  expect(s.readSetting('search')).toBeNull()
  expect(apply).toHaveBeenCalled()
  // Also not when the server cannot be reached.
  store.set('search', '{"mode":"regex"}').set('settings-user', 'ann')
  settings.mockRejectedValue(new Error('offline'))
  await s.loadSettings('bob')
  expect(s.readSetting('search')).toBeNull()
})

it('sends the last of several changes, and again after an error', async () => {
  const s = await load()
  await s.loadSettings('ann')
  saveSetting.mockRejectedValueOnce(new Error('offline'))
  s.saveSetting('bus-missing-frames', 3)
  s.saveSetting('bus-missing-frames', 10)
  await vi.advanceTimersByTimeAsync(1000)
  expect(saveSetting).toHaveBeenCalledTimes(1)
  settings.mockResolvedValue({ 'bus-missing-frames': 1 })
  await s.loadSettings('ann')
  expect(s.readSetting('bus-missing-frames')).toBe(10) // it is newer
  await vi.runAllTimersAsync()
  expect(saveSetting).toHaveBeenLastCalledWith('bus-missing-frames', 10, false)
  expect(saveSetting).toHaveBeenCalledTimes(2)
})
