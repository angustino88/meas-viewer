import type { Group, KeptSignal, SignalInfo } from '../../api/types'

/** The signals of an answer in the archive as if their recording was still there, so that its searches and proposals can be read, and become the pattern of a case. */
export function groupsOf(signals: KeptSignal[]): Group[] {
  const groups = new Map<string, Group>()
  for (const { id, name, unit, group, source, value_table } of signals) {
    const key = JSON.stringify([group, source])
    if (!groups.has(key)) groups.set(key, { id: key, name: group, source, kind: 'decoded', sample_count: 1, state: 'READY', signals: [] } as unknown as Group)
    groups.get(key)!.signals.push({ id, name, unit, value_table, kind: 'numeric', formula: null, inputs: null } as unknown as SignalInfo)
  }
  return [...groups.values()]
}
