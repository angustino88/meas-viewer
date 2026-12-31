/** Rows of the trace that are selected together: the first and the last one of each part, in order and apart from each other. */
export type Rows = [number, number][]

export const isPicked = (rows: Rows, row: number) => rows.some(([first, last]) => row >= first && row <= last)
export const pickedCount = (rows: Rows) => rows.reduce((n, [first, last]) => n + last - first + 1, 0)
export const span = (a: number, b: number): Rows => [[Math.min(a, b), Math.max(a, b)]]

/** With `row` if it was not there, or without it. */
export function togglePicked(rows: Rows, row: number): Rows {
  if (isPicked(rows, row)) {
    return rows.flatMap(([first, last]): Rows => (row < first || row > last ? [[first, last]] : ([[first, row - 1], [row + 1, last]] as Rows).filter(([a, b]) => a <= b)))
  }
  const result: Rows = []
  for (const [first, last] of [...rows, [row, row] as [number, number]].sort((a, b) => a[0] - b[0])) {
    const before = result.at(-1)
    if (before && before[1] === first - 1) before[1] = last
    else result.push([first, last])
  }
  return result
}

/** For a table in another program: more than one row has the names of the columns above. */
export const tableText = (head: string[], lines: string[]) => (lines.length > 1 ? [head.join('\t'), ...lines] : lines).join('\n')
export const MOST_COPIED = 10_000
