import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api } from '../../api/client'
import type { Group } from '../../api/types'
import { channelName, idText } from '../../shared/buses'
import { forgetResults, reloadGroups } from '../workspace/groups'
import type { Exchange } from './diagnostics'

/** The numbers that a tester has read are signals too. The server finds them only after somebody has opened the recording or uses a file with names, so the list can come later than the others. */
export function useDidSignals(id: string, canLog: boolean, groups: Group[] | undefined) {
  const { data } = useQuery({
    queryKey: ['did-signals', id], queryFn: () => api.didSignals(id), enabled: canLog, staleTime: Infinity,
    refetchInterval: (q) => (q.state.data?.status === 'pending' ? 1000 : false),
  })
  const known = groups?.filter((g) => g.kind === 'uds').length
  useEffect(() => {
    if (known === undefined || !data || data.status === 'pending' || data.groups === known) return
    void reloadGroups(id).then(() => forgetResults(id))
  }, [id, data, known === undefined]) // once for each answer, also if the list is still another one then
}

/** Those of the identifiers in a response. */
export function curvesOf({ sid, state, ecu, numbers }: Pick<Exchange, 'sid' | 'state' | 'ecu' | 'numbers'>, groups: Group[]): Group[] {
  if (sid !== 0x22 || (state !== 'positive' && state !== 'alone')) return []
  const source = `${channelName(ecu.channel)}, ${idText(ecu)}`
  const dids = new Set(numbers.split(' '))
  return groups.filter((g) => g.kind === 'uds' && g.source === source && dids.has(g.name.slice(0, 6)))
}
