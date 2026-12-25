import type { DatabaseMessageRow, DatabaseNode, MessageDifference } from '../../api/types'
import { levelOf } from './compare'

/** A node is an ECU, or whatever else a file names as a sender or receiver. */
export type Role = 'any' | 'sends' | 'receives'
export interface NodeFilter { name: string; role: Role }
export const ROLES: { id: Role; name: string }[] = [{ id: 'any', name: 'Sends or receives' }, { id: 'sends', name: 'Sends' }, { id: 'receives', name: 'Receives' }]

/**
 * What concerns one node. A sender has to care for everything in its message, a receiver only for the message itself
 * and for the signals that it reads. The files can say different things, so it counts what one of them says.
 */
export function ofNode(differences: MessageDifference[], node: NodeFilter | null): MessageDifference[] {
  if (!node) return differences
  const { name, role } = node
  return differences.flatMap((d): MessageDifference[] => {
    if (role !== 'receives' && d.senders.includes(name)) return [d]
    if (role === 'sends' || !d.receivers.includes(name)) return []
    if (d.status !== 'changed') return [d]
    const signals = d.signals.filter((s) => s.receivers.includes(name))
    return d.changes.length || signals.length ? [{ ...d, signals, level: levelOf(d.changes, signals) }] : []
  })
}

/** How many differences each node has, in one go because there can be hundreds of nodes. As `ofNode` counts them. */
export function perNode(differences: MessageDifference[]): Map<string, number> {
  const counts = new Map<string, number>()
  for (const d of differences) {
    const whole = d.status !== 'changed' || d.changes.length > 0
    const receivers = whole ? d.receivers : d.signals.flatMap((s) => s.receivers)
    for (const name of new Set([...d.senders, ...receivers])) counts.set(name, (counts.get(name) ?? 0) + 1)
  }
  return counts
}

const KEY = { any: 'messages', sends: 'senders', receives: 'receivers' } as const
/** All messages that a node has in this role. */
export const messagesOf = (nodes: DatabaseNode[], { name, role }: NodeFilter) => nodes.find((x) => x.name === name)?.[KEY[role]] ?? 0

// One file

const sendersOf = (m: DatabaseMessageRow) => (m.senders ? m.senders.split(', ') : [])

export const hasNode = (m: DatabaseMessageRow, { name, role }: NodeFilter) =>
  (role !== 'receives' && sendersOf(m).includes(name)) || (role !== 'sends' && m.receivers.includes(name))

export function nodesOf(messages: DatabaseMessageRow[]): Map<string, number> {
  const counts = new Map<string, number>()
  for (const m of messages) for (const name of new Set([...sendersOf(m), ...m.receivers])) counts.set(name, (counts.get(name) ?? 0) + 1)
  return counts
}
