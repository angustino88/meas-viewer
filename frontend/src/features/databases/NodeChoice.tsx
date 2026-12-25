import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { formatCount } from '../../shared/format'
import type { PairsByHand } from '../../api/types'
import type { BusChoice } from '../trace/databases'
import { currentNode, type NodeFilter, nodesOf, nodeText, perNode, type Role, ROLES } from './nodes'
import { comparisonQuery, messagesQuery } from './queries'

interface Props { value: NodeFilter | null; set: (to: NodeFilter | null) => void }

/** Only what one node sends or receives. Each node says how much is different for it. */
export function ComparedNodes({ first, second, pairs, value, set }: Props & { first: BusChoice; second: BusChoice; pairs: PairsByHand }) {
  const { data } = useQuery(comparisonQuery(first, second, pairs))
  const options = useMemo(() => {
    const different = perNode(data?.differences ?? [])
    return (data?.nodes ?? []).map((x) => ({ name: x.name, text: `${nodeText(data!.nodes, x.name)}: ${formatCount(different.get(x.name) ?? 0)} of ${formatCount(x.messages)} different` }))
  }, [data])
  return <NodeChoice options={options} ready={!!data} value={currentNode(data?.nodes ?? [], value)} set={set} />
}

export function NodesOfFile({ of, ...rest }: Props & { of: BusChoice }) {
  const { data } = useQuery(messagesQuery(of))
  const options = useMemo(() => [...nodesOf(data?.messages ?? [])].sort(([a], [b]) => a.localeCompare(b)).map(([name, n]) => ({ name, text: `${name}: ${formatCount(n)} message${n === 1 ? '' : 's'}` })), [data])
  return <NodeChoice options={options} ready={!!data} {...rest} />
}

function NodeChoice({ options, ready, value, set }: Props & { options: { name: string; text: string }[]; ready: boolean }) {
  if (!ready) return null
  if (!options.length && !value) return <span className="muted node-choice" title="Neither senders nor receivers have names here">No node names in the file</span>
  const known = !value || options.some((x) => x.name === value.name)
  return (
    <div className="node-choice">
      <label className="inline" title="Only the messages of one ECU">Node
        <select value={value?.name ?? ''} onChange={(e) => set(e.target.value ? { name: e.target.value, role: value?.role ?? 'any' } : null)}>
          <option value="">All nodes</option>
          {!known && <option value={value.name}>{value.name} (not in these files)</option>}
          {options.map((x) => <option key={x.name} value={x.name}>{x.text}</option>)}
        </select>
      </label>
      {value && (
        <div className="segmented" role="group" aria-label={`What ${value.name} does`}>
          {ROLES.map((x: { id: Role; name: string }) => <button key={x.id} type="button" aria-pressed={value.role === x.id} onClick={() => set({ ...value, role: x.id })}>{x.name}</button>)}
        </div>
      )}
    </div>
  )
}
