import type { Measurement } from '../../api/types'

export interface Sorting { by: 'name' | 'recorded' | 'created' | 'length' | 'size'; down: boolean }

const VALUES: Record<Sorting['by'], (m: Measurement) => string | number | null> = {
  name: (m) => m.filename,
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
    return down ? -order : order
  })
}
