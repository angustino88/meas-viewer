import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Group } from '../../api/types'
import { forgetMissing } from '../analysis/events'
import { useWorkspace } from './store'

const RESULTS = new Set(['series', 'overview', 'probes', 'statistics', 'events', 'xy', 'histogram', 'spectrum', 'table', 'vehicle'])

/** Reads the signal list again after signals were created, changed or deleted. */
export async function reloadGroups(measurementId: string): Promise<Group[]> {
  const groups = await queryClient.fetchQuery({ queryKey: ['channels', measurementId], queryFn: () => api.channels(measurementId), staleTime: 0 })
  const { removeGroups, refresh } = useWorkspace.getState()
  removeGroups(new Set(groups.map((g) => g.id)))
  refresh(groups)
  forgetMissing(groups)
  void queryClient.invalidateQueries({ queryKey: ['vehicle-setup', measurementId] }) // a DBC file brings other signals
  return groups
}

/** A changed formula gives other values, also for the signals that are calculated from it. */
export const forgetResults = (measurementId: string) =>
  queryClient.invalidateQueries({ predicate: ({ queryKey }) => queryKey[1] === measurementId && RESULTS.has(String(queryKey[0])) })
