import type { Measurement } from '../../api/types'

export interface Sorting { by: 'created' | 'recorded' | 'name' | 'format' | 'length' | 'size'; down: boolean }
export const USUAL: Sorting = { by: 'created', down: true }
/** `first` is the way that most people want. */
export const SORTINGS: Record<Sorting['by'], { name: string; down: string; up: string; first: 'down' | 'up' }> = {
  created: { name: 'Uploaded', down: 'Newest first', up: 'Oldest first', first: 'down' },
  recorded: { name: 'Recorded', down: 'Newest first', up: 'Oldest first', first: 'down' },
  name: { name: 'File name', down: 'Z to A', up: 'A to Z', first: 'up' },
  format: { name: 'Type', down: 'Z to A', up: 'A to Z', first: 'up' },
  length: { name: 'Length', down: 'Longest first', up: 'Shortest first', first: 'down' },
  size: { name: 'Size', down: 'Largest first', up: 'Smallest first', first: 'down' },
}

const VALUES: Record<Sorting['by'], (m: Measurement) => string | number | null> = {
  name: (m) => m.filename,
  format: (m) => m.format,
  recorded: (m) => (m.start_time_ns === null ? null : Number(m.start_time_ns)),
  created: (m) => Date.parse(m.created_at),
  length: (m) => m.duration_ns,
  size: (m) => m.size_bytes,
}
const names = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }) // drive2 before drive10

/** Files without the value come last in both directions. */
export function sortFiles(files: Measurement[], { by, down }: Sorting): Measurement[] {
  const value = VALUES[by]
  return [...files].sort((a, b) => {
    const [x, y] = [value(a), value(b)]
    if (x === null || y === null) return Number(x === null) - Number(y === null)
    const order = typeof x === 'string' ? names.compare(x, y as string) : x - (y as number)
    return (down ? -order : order) || names.compare(a.filename, b.filename)
  })
}
