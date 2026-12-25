import { type ReactNode, useState } from 'react'
import type { Database } from '../../api/types'
import { busName } from '../../shared/buses'
import { formatCount } from '../../shared/format'
import { Icon, IconButton } from '../../shared/ui'

/** All database files of a workspace. One is opened with a click, and two are compared. */
export function Library({ files, editable, open, compare, remove, removing, children }: { files: Database[]; editable: boolean; open: (file: Database) => void; compare: (before: Database, after: Database) => void; remove: (file: Database) => void; removing: boolean; children: ReactNode }) {
  const [ticked, setTicked] = useState<string[]>([])
  const chosen = files.filter((f) => ticked.includes(f.id)).sort((a, b) => a.created_at.localeCompare(b.created_at))
  /** A third one takes the place of the one that was ticked first. */
  const tick = (id: string, on: boolean) => setTicked(on ? [...ticked.filter((x) => files.some((f) => f.id === x)), id].slice(-2) : ticked.filter((x) => x !== id))
  return (
    <div className="database-library">
      <div className="database-tools">
        <span className="muted">Click a file to open it, or tick two to compare them.</span>
        <span className="spacer" />
        {children}
        <button type="button" className="primary" disabled={chosen.length !== 2} title={chosen.length === 2 ? `${chosen[0]!.filename} is the old one, because it was added first` : 'Tick two files first'} onClick={() => compare(chosen[0]!, chosen[1]!)}><Icon name="compare" /> Compare</button>
      </div>
      <div className="library-files">
        <table className="file-table">
          <thead><tr><th>File</th><th>Format</th><th>Buses</th><th className="right">Messages</th><th>Added</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {files.map((f) => (
              <tr key={f.id} className="ready">
                <td><div className="file-name"><input type="checkbox" aria-label={`Compare ${f.filename}`} checked={ticked.includes(f.id)} onChange={(e) => tick(f.id, e.target.checked)} /><button type="button" className="link" onClick={() => open(f)}>{f.filename}</button></div></td>
                <td className="muted">{f.filename.split('.').pop()!.toUpperCase()}</td>
                <td>{f.clusters.length ? f.clusters.map((c, i) => <span key={i} className="tag bus" title={`${busName(c.bus)}, ${formatCount(c.messages)} messages`}>{c.name}</span>) : busName(0)}{f.has_j1939 && <span className="tag bus">J1939</span>}</td>
                <td className="right">{formatCount(f.message_count)}</td>
                <td className="muted">{new Date(f.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}</td>
                <td className="actions">{editable && <IconButton icon="trash" label={`Delete ${f.filename} from the library`} disabled={removing} onClick={() => remove(f)} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
