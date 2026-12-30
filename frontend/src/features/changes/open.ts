import type { Frame } from '../../api/types'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { keyOf } from '../trace/messages'
import { EMPTY, type Form, shortSeconds } from './changes'
import { useChanging } from './state'

/** From P1 to P2, if both are on. */
export function betweenProbes(): Pick<Form, 'start' | 'end'> | null {
  const { probes, probeCount } = useWorkspace.getState()
  if (!probes || probeCount !== 2) return null
  const [start, end] = [probes.p1, probes.p2].sort((a, b) => a - b) as [number, number]
  return { start: shortSeconds(Math.max(start, 0)), end: shortSeconds(Math.max(end, 0)) }
}

/** Opens the dialog with a new change of the message in this row of the trace. */
export function changeMessage(row: Frame) {
  const when = betweenProbes() ?? { start: shortSeconds(row.t_ns), end: '' }
  useChanging.setState({ form: { at: null, form: { ...EMPTY, ...when, message: keyOf(row) ?? '', data: row.pdu ? '' : row.data } } })
  useLayout.setState({ changing: 'edit' })
}
