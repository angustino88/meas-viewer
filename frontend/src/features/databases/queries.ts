import { queryOptions } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { DatabaseComparison, PairsByHand } from '../../api/types'
import type { BusChoice } from '../trace/databases'

// A file in the library never changes, so its content is asked for only once.

const both = (first: BusChoice, second: BusChoice) => [first.id, first.cluster, second.id, second.cluster]

export const comparisonQuery = (first: BusChoice, second: BusChoice, pairs: PairsByHand) => queryOptions({
  queryKey: ['database-comparison', ...both(first, second), pairs.joined, pairs.apart], queryFn: () => api.compareDatabases(first, second, pairs), staleTime: Infinity,
  // The list stays while it is compared again with other pairs, but not with other files.
  placeholderData: (before: DatabaseComparison | undefined, query) => (both(first, second).every((x, i) => query?.queryKey[i + 1] === x) ? before : undefined),
})
export const similarQuery = (first: BusChoice, second: BusChoice, pairs: PairsByHand, side: 'before' | 'after', number: number, text = '') => queryOptions({
  queryKey: ['similar-messages', ...both(first, second), pairs.joined, pairs.apart, side, number, text], queryFn: () => api.similarMessages(first, second, pairs, side, number, text), staleTime: Infinity,
})
export const keptQuery = (workspace: string) => queryOptions({ queryKey: ['comparisons', workspace], queryFn: () => api.comparisons(workspace), refetchInterval: 15_000, staleTime: 0 })
export const messagesQuery = (of: BusChoice) => queryOptions({ queryKey: ['database-messages', of.id, of.cluster], queryFn: () => api.databaseMessages(of), staleTime: Infinity })
export const messageQuery = (of: BusChoice, number: number) => queryOptions({ queryKey: ['database-message', of.id, of.cluster, number], queryFn: () => api.databaseMessage(of, number), staleTime: Infinity })
