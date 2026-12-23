import type { CheckNames, Group } from '../../api/types'
import { createSearch } from '../../shared/search'

/** One name in every line. A comma does not belong to a name either. */
export const readNames = (text: string) => [...new Set(text.split(/[\n,;]/).map((x) => x.trim()).filter(Boolean))]

/** The signals of the DBC files that these names choose, as the server does it: a counter is not a checksum too. */
export function namedSignals({ counters, checksums }: Pick<CheckNames, 'counters' | 'checksums'>, groups: Group[]): Pick<CheckNames, 'counters' | 'checksums'> {
  const all = groups.filter((g) => g.kind === 'decoded').flatMap((g) => g.signals.map((s) => s.name))
  const find = (names: string[]) => {
    const searches = names.map((x) => createSearch(x, { mode: 'wildcards', matchCase: false, comments: false }))
    return new Set(all.filter((name) => searches.some((s) => s.test({ name }))))
  }
  const found = find(counters)
  return { counters: [...found], checksums: [...find(checksums)].filter((name) => !found.has(name)) }
}
