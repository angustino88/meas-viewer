import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { KeptComparison } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Icon, IconButton, Notice } from '../../shared/ui'
import { dateOf } from './review'

/** Comparisons on which people of the workspace work or have worked. `label` tells files with the same name apart. */
export function KeptList({ of, open, label }: { of: KeptComparison[]; open: (x: KeptComparison) => void; label: Map<string, string> }) {
  const client = useQueryClient()
  const remove = useMutation({ mutationFn: (id: string) => api.removeComparison(id), onSettled: () => Promise.all(['comparisons', 'database-review'].map((key) => client.invalidateQueries({ queryKey: [key] }))) })
  if (!of.length) return null
  const bus = (name: string) => name && <span className="tag bus">{name}</span>
  const ask = (x: KeptComparison) => { if (confirm(`Delete the comparison of “${x.before_name}” and “${x.after_name}”, with what was reviewed and written? The two files stay.`)) remove.mutate(x.id) }
  return (
    <section className="kept-comparisons" aria-label="Comparisons">
      <h3>Comparisons <span className="muted small">What somebody has reviewed, commented or worked on together stays here for everybody in this workspace</span></h3>
      {remove.error && <Notice tone="error">{remove.error.message}</Notice>}
      <div className="library-files">
        <table className="file-table">
          <thead><tr><th>Old file</th><th>New file</th><th className="right">Reviewed</th><th className="right">Comments</th><th>Last change</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {of.map((x) => (
              <tr key={x.id} className="ready">
                <td><button type="button" className="link" title="Open this comparison" onClick={() => open(x)}>{label.get(x.before) ?? x.before_name}</button> {bus(x.before_cluster)}</td>
                <td><button type="button" className="link" title="Open this comparison" onClick={() => open(x)}>{label.get(x.after) ?? x.after_name}</button> {bus(x.after_cluster)}
                  {x.live.length > 0 && <button type="button" className="tag live" title={`${x.live.join(', ')} ${x.live.length === 1 ? 'works' : 'work'} on it now. Click to join`} onClick={() => open(x)}><Icon name="live" size={13} /> Collaborating: {x.live.length > 2 ? `${x.live.length} people` : x.live.join(', ')}</button>}</td>
                <td className="right">{formatCount(x.reviewed)}</td>
                <td className="right">{formatCount(x.comments)}</td>
                <td className="muted">{dateOf(x.updated_at)}<div className="small">{x.updated_by}</div></td>
                <td className="actions">{x.can_delete && <IconButton icon="trash" label={`Delete the comparison of ${x.before_name} and ${x.after_name}`} disabled={remove.isPending} onClick={() => ask(x)} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
