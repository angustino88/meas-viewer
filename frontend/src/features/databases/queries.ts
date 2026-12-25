import { queryOptions } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { BusChoice } from '../trace/databases'

// A file in the library never changes, so its content is asked for only once.

export const comparisonQuery = (first: BusChoice, second: BusChoice) => queryOptions({
  queryKey: ['database-comparison', first.id, first.cluster, second.id, second.cluster], queryFn: () => api.compareDatabases(first, second), staleTime: Infinity,
})
export const messagesQuery = (of: BusChoice) => queryOptions({ queryKey: ['database-messages', of.id, of.cluster], queryFn: () => api.databaseMessages(of), staleTime: Infinity })
export const messageQuery = (of: BusChoice, number: number) => queryOptions({ queryKey: ['database-message', of.id, of.cluster, number], queryFn: () => api.databaseMessage(of, number), staleTime: Infinity })
