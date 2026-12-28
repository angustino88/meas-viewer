import type { Virtualizer } from '@tanstack/react-virtual'
import { expect, test } from 'vitest'
import { rowHeight } from './rowHeight'

const list = (sizes: number[]) => ({
  options: { estimateSize: () => 23, getItemKey: (i: number) => i, horizontal: false },
  indexFromElement: () => 0, itemSizeCache: new Map(), measurementsCache: sizes.map((size) => ({ size })),
}) as unknown as Virtualizer<HTMLDivElement, HTMLElement>
const row = (offsetHeight: number) => ({ offsetHeight }) as HTMLElement
const seen = (blockSize: number) => ({ borderBoxSize: [{ blockSize, inlineSize: 500 }] }) as unknown as ResizeObserverEntry

test('a row that can be seen is measured', () => {
  expect(rowHeight(row(23), undefined, list([]))).toBe(23)
  expect(rowHeight(row(180), seen(180), list([23]))).toBe(180)
})

// Rows of 0 all fit into the list, so it rendered more and more of them and the page failed.
test('a hidden row is never 0 high', () => {
  expect(rowHeight(row(0), undefined, list([]))).toBe(23)
  expect(rowHeight(row(0), seen(0), list([180]))).toBe(180) // with its details open
})
