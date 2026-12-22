import { expect, it, vi } from 'vitest'

vi.stubGlobal('matchMedia', () => ({ addEventListener() {}, removeEventListener() {} }))
const { align } = await import('./align')

it('keeps gaps open when other signals have points inside them', () => {
  const a = { t_ns: [0, 10, 20, 40, 50].map((t) => t * 1e9), values: [1, 2, null, 4, 5] }
  const b = { t_ns: [5, 15, 25, 35, 45].map((t) => t * 1e9), values: [9, 9, 9, 9, 9] }
  const [x, first, second] = align([a, b]) as [number[], unknown[], unknown[]]
  expect(x).toEqual([0, 5, 10, 15, 20, 25, 35, 40, 45, 50])
  expect(first).toEqual([1, undefined, 2, null, null, null, null, 4, undefined, 5])
  expect(second.filter((v) => v === 9)).toHaveLength(5)
  expect(second).not.toContain(null)
})
