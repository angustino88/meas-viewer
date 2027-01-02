import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { LostSignal, PairsByHand } from '../../api/types'
import { Dialog, Notice } from '../../shared/ui'
import type { BusChoice } from '../trace/databases'

export const lostQuery = (first: BusChoice, second: BusChoice, pairs: PairsByHand) => queryOptions({
  queryKey: ['lost-signals', first.id, first.cluster, second.id, second.cluster, pairs.joined, pairs.apart], queryFn: () => api.lostSignals(first, second, pairs), staleTime: 0,
})

const KINDS: Record<string, string> = { display: 'display', check: 'check', case: 'case' }
export const placesText = (places: { kind: string; name: string }[]) => places.map((p) => (KINDS[p.kind] ? `${KINDS[p.kind]} “${p.name}”` : 'your vehicle view')).join(', ')

const keyOf = (x: LostSignal) => `${x.message}\n${x.signal}`
/** The vehicle view belongs to one person, who chooses the signals there. */
const canRename = (x: LostSignal) => x.new_signal !== null && x.places.some((p) => p.kind !== 'vehicle')

/** First what can be changed here, and last what is gone. */
const order = (x: LostSignal) => (canRename(x) ? 0 : x.new_signal ? 1 : 2)

/** Which displays, checks and cases lose a signal with the new file, and gives them the new names. */
export function UsageDialog({ open, onClose, first, second, pairs, names, editable }: { open: boolean; onClose: () => void; first: BusChoice; second: BusChoice; pairs: PairsByHand; names: [string, string]; editable: boolean }) {
  const client = useQueryClient()
  const lost = useQuery(lostQuery(first, second, pairs))
  const [changed, setChanged] = useState<Record<string, boolean>>({}) // ticks that are not as they were
  const rows = [...(lost.data ?? [])].sort((a, b) => order(a) - order(b))
  const ticked = (x: LostSignal) => canRename(x) && (changed[keyOf(x)] ?? x.sure)
  const chosen = rows.filter(ticked)
  const rename = useMutation({
    mutationFn: () => api.renameSignals(first, second, pairs, chosen.map(({ message, signal }) => ({ message, signal }))),
    onSettled: () => { for (const key of ['lost-signals', 'displays', 'checks', 'measurements', 'knowledge', 'knowledge-entry']) void client.invalidateQueries({ queryKey: [key] }) },
  })
  const close = () => { rename.reset(); setChanged({}); onClose() }
  const count = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`
  return (
    <Dialog title="Used in this workspace" open={open} onClose={close} className="usage-dialog">
      <p>Displays, checks, solved cases and the vehicle view find signals by their names. With {names[1]}, these signals can no longer be found:</p>
      {(rename.error ?? lost.error) && <Notice tone="error">{(rename.error ?? lost.error)!.message}</Notice>}
      {rename.data && <p role="status"><b>{count(rename.data.displays, 'display')}, {count(rename.data.checks, 'check')} and {count(rename.data.cases, 'case')} have the new names now.</b></p>}
      {rows.length > 0 && (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th><span className="sr-only">Rename</span></th><th>Signal</th><th>New name</th><th>Used in</th></tr></thead>
            <tbody>
              {rows.map((x) => (
                <tr key={keyOf(x)}>
                  <td><input type="checkbox" aria-label={`New name for ${x.signal}`} disabled={!editable || !canRename(x)} checked={ticked(x)} onChange={(e) => setChanged({ ...changed, [keyOf(x)]: e.target.checked })} /></td>
                  <td>{x.signal}<div className="muted small">{x.message}</div></td>
                  <td>{x.new_signal === null ? <span className="error-text">Removed</span> : <>{x.new_signal}<div className="muted small">{x.new_message}{!x.sure && ', probably'}</div></>}</td>
                  <td>{placesText(x.places)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!rows.length && lost.data && !rename.data && <p className="muted">No changes are required.</p>}
      <p className="muted small">With the new names, displays, checks and cases fit to recordings with {names[1]}, and no longer to those with {names[0]}. To undo this, swap the two files and repeat the step.</p>
      <footer>
        <span className="muted">{!editable && 'You can only view this workspace.'}</span>
        <button type="button" className="primary" disabled={!editable || !chosen.length || rename.isPending} onClick={() => rename.mutate()}>Use the new names{chosen.length ? ` (${chosen.length})` : ''}</button>
      </footer>
    </Dialog>
  )
}
