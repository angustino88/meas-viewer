import { beforeEach, expect, it, vi } from 'vitest'

const store = new Map<string, string>()
vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) })

/** Like opening the page again: nothing is left but the storage. */
async function open() {
  vi.resetModules()
  const { useWorkspace } = await import('./store')
  const style = await import('./style')
  const add = (...names: string[]) => useWorkspace.getState().addMany(names.map((name) => ({ signal: { id: `id-${name}`, name, unit: '' } as never, group: { id: 'g', name: 'G' } as never })))
  const get = (name: string) => useWorkspace.getState().signals[`id-${name}`]!
  return { ...style, state: useWorkspace.getState, add, get }
}
beforeEach(() => store.clear())

it('changes several signals, but only the chosen property', async () => {
  const { state, add, get } = await open()
  add('a', 'b', 'c')
  state().setStyle(['id-b'], { width: 4 })
  state().setStyle(['id-a', 'id-b', 'gone'], { marker: 'square' })
  expect([get('a').style.width, get('b').style.width]).toEqual([1.5, 4])
  expect([get('a'), get('b'), get('c')].map((s) => s.style.marker)).toEqual(['square', 'square', 'circle'])
  expect(get('a').color).not.toBe(get('b').color)
})

it('keeps the properties for the next recording with this signal name', async () => {
  const first = await open()
  first.add('Speed', 'Torque')
  first.state().setStyle(['id-Speed'], { color: 5, line: 'dot' })
  const second = await open()
  second.add('Torque', 'Speed')
  expect(second.get('Speed')).toMatchObject({ color: 5, style: { line: 'dot', width: 1.5 } })
  expect(second.get('Torque').color).toBe(0) // nothing was set for it
  second.state().setStyle(['id-Speed'], null)
  expect(second.get('Speed').style).toEqual(second.DEFAULT_STYLE)
  const third = await open()
  third.add('Speed')
  expect(third.get('Speed').style.line).toBe('solid')
})

it('ignores damaged or unknown entries in the storage', async () => {
  store.set('signal-styles', JSON.stringify({ a: { line: 'zigzag', width: 900, marker: 'ring', custom: 'url(x)', evil: 1 }, b: 7 }))
  const { savedStyle, add, get, DEFAULT_STYLE } = await open()
  expect(savedStyle('a')).toEqual({ marker: 'ring' })
  expect(savedStyle('b')).toEqual({})
  expect(savedStyle('constructor')).toEqual({})
  add('a')
  expect(get('a').style).toEqual({ ...DEFAULT_STYLE, marker: 'ring' })
  store.set('signal-styles', '{broken')
  expect((await open()).savedStyle('a')).toEqual({})
})

it('writes values in the chosen format', async () => {
  const { writeValue } = await open()
  expect(writeValue(3.14159, '2')).toBe('3.14')
  expect(writeValue(255, 'hex')).toBe('0xFF')
  expect(writeValue(-5, 'bin')).toBe('−0b101')
  expect(['0b1010', '0b1 0000', '0b1111 1010', '0b1 0000 0000']).toEqual([10, 16, 250, 256].map((v) => writeValue(v, 'bin')))
  expect(writeValue(1.5, 'hex', '1.5')).toBe('1.5') // no whole number
  expect(writeValue('Running', 'hex', 'Running')).toBe('Running')
  expect(writeValue(12, 'auto', 'twelve')).toBe('twelve')
})

it('knows what is beyond the limits, and saves only numbers as limits', async () => {
  const { isOutside, cleanStyle, DEFAULT_STYLE } = await open()
  expect([1, 2, 5, 9, null, 'Off'].map((v) => isOutside({ low: 2, high: 5 }, v))).toEqual([true, false, false, true, false, false])
  expect(isOutside(DEFAULT_STYLE, 1e9)).toBe(false)
  expect(cleanStyle({ low: 0, high: null })).toEqual({ low: 0, high: null })
  expect(cleanStyle({ low: '3', high: NaN })).toEqual({})
})
