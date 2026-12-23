import { expect, it } from 'vitest'
import { previewSample } from './data'

const data = { t_ns: [0, 100, 200, 300], values: [1, 3, null, 5] }

it('shows at a probe what the server will answer, for every way to read between samples', () => {
  expect(previewSample(data, 80, 'previous')).toEqual({ t: 0, value: 1 })
  expect(previewSample(data, 80, 'nearest')).toEqual({ t: 100, value: 3 })
  expect(previewSample(data, 50, 'nearest')).toEqual({ t: 0, value: 1 })
  expect(previewSample(data, 50, 'linear')).toEqual({ t: 50, value: 2 })
  expect(previewSample(data, 50, 'exact')).toBeUndefined()
  for (const method of ['previous', 'nearest', 'linear', 'exact'] as const) expect(previewSample(data, 100, method)).toEqual({ t: 100, value: 3 })
})

it('has no value next to an invalid sample or outside of the signal', () => {
  expect(previewSample(data, 250, 'linear')?.value).toBeNull()
  expect(previewSample(data, 200, 'previous')?.value).toBeNull()
  expect(previewSample(data, 301, 'previous')).toBeUndefined()
  expect(previewSample({ t_ns: [], values: [] }, 0, 'previous')).toBeUndefined()
})
