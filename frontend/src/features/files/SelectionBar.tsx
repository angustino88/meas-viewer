import type { BulkAction, Measurement, Workspace } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Icon } from '../../shared/ui'
import { openTogether } from '../workspace/openFiles'
import { recordings } from './Trash'

/** What can be done with several files at once. */
export function SelectionBar({ files, targets, busy, act, clear }: { files: Measurement[]; targets: Workspace[]; busy: boolean; act: (action: BulkAction, workspace?: Workspace) => void; clear: () => void }) {
  const all = files.filter((m) => m.status === 'READY')
  const ready = all.length
  return (
    <div className="selection" role="toolbar" aria-label="Selected files">
      <b>{recordings(files.length)} selected</b><span className="muted">{formatBytes(files.reduce((sum, m) => sum + m.size_bytes, 0))}</span>
      <span className="spacer" />
      {ready > 1 && <button type="button" className="primary" title="One is shown at a time, all with the same signals and view" onClick={() => openTogether(all)}><Icon name="layers" /> Open together</button>}
      {targets.length > 0 && (
        <select aria-label="Move the selected files to" value="" disabled={busy || !ready} onChange={(e) => act('move', targets.find((w) => w.id === e.target.value))}>
          <option value="" disabled>Move to</option>
          {targets.map((w) => <option key={w.id} value={w.id}>{w.name}{!w.mine && ` (${w.owner})`}</option>)}
        </select>
      )}
      {files.every((m) => m.keep)
        ? <button type="button" disabled={busy} title="They are deleted again when nobody opens them" onClick={() => act('release')}><Icon name="pin" /> Do not keep</button>
        : <button type="button" disabled={busy || !ready} title="They are not deleted when nobody opens them" onClick={() => act('keep')}><Icon name="pin" /> Keep</button>}
      <button type="button" disabled={busy || !ready} onClick={() => act('check')}><Icon name="checks" /> Check again</button>
      <button type="button" className="danger" disabled={busy} onClick={() => act('delete')}><Icon name="trash" /> Delete</button>
      <button type="button" onClick={clear}>Clear selection</button>
    </div>
  )
}
