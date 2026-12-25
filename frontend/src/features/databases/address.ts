import type { Database, DatabaseBus } from '../../api/types'
import { type BusChoice, busesOf } from '../trace/databases'
import { partner, sameBus } from './compare'

/** What the page shows. It is in the address, so that a link, a reload and the back button work. */
export interface Shown { space: string | null; first: DatabaseBus | null; second: DatabaseBus | null; overview: boolean }

export function readAddress(query: string): Shown {
  const q = new URLSearchParams(query)
  const bus = (file: string, name: string) => { const id = q.get(file); return id ? { id, cluster: q.get(name) ?? '' } : null }
  const first = bus('file', 'bus')
  return { space: q.get('in'), first, second: first && bus('with', 'withbus'), overview: q.get('view') === 'buses' }
}

export function addressOf({ space, first, second, overview }: Shown): string {
  const q = new URLSearchParams()
  if (first) {
    if (space) q.set('in', space)
    q.set('file', first.id)
    if (first.cluster) q.set('bus', first.cluster)
    if (second) {
      q.set('with', second.id)
      if (second.cluster) q.set('withbus', second.cluster)
      if (overview) q.set('view', 'buses')
    }
  }
  const text = q.toString()
  return `#/databases${text && `?${text}`}`
}

/** The bus of the library that an address means. Without its name, the first one, or the one that fits to `of`. */
export function findBus(files: Database[], wanted: DatabaseBus | null, of: BusChoice | null = null): BusChoice | null {
  const file = files.find((d) => d.id === wanted?.id)
  if (!file) return null
  const exact = busesOf([file]).find((c) => sameBus(c, wanted))
  return exact && (!of || exact.bus === of.bus) ? exact : partner(file, of)
}
