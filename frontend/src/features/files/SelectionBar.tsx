import type { BulkAction, Folder, Measurement, Workspace } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Icon } from '../../shared/ui'
import { openMembership, useMay } from '../membership/state'
import { openInOneWindow } from '../workspace/session'
import { LETTERS } from '../workspace/store'
import { MOST_FILES, openInTabs, openTogether } from '../workspace/openFiles'
import { MoveSelect, type Target } from './MoveSelect'
import { recordings } from './Trash'

/** What can be done with several files at once. */
export function SelectionBar({ files, folders, targets, busy, act, newFolder, clear }: { files: Measurement[]; folders: Folder[]; targets: Workspace[]; busy: boolean; act: (action: BulkAction, to?: Target) => void; newFolder: () => void; clear: () => void }) {
  const all = files.filter((m) => m.status === 'READY')
  const ready = all.length
  const keeping = useMay('keep')
  const mine = files.every((m) => m.mine) // else they can only be opened
  return (
    <div className="selection" role="toolbar" aria-label="Selected files">
      <b>{recordings(files.length)} selected</b><span className="muted">{formatBytes(files.reduce((sum, m) => sum + m.size_bytes, 0))}</span>
      <span className="spacer" />
      {ready > MOST_FILES && <span className="muted">The first {MOST_FILES} are opened</span>}
      {ready > 1 && <>
        <button type="button" className="primary" title="Each file gets its own tab, with its own signals and view" onClick={() => openInTabs(all)}><Icon name="tabs" /> Open in tabs</button>
        {ready <= LETTERS.length + 1 && <button type="button" title="One graph with one time axis, and one assistant for all of them, such as for the bus log and the measurement file of one drive" onClick={() => openInOneWindow(all)}><Icon name="compare" /> Open in one window</button>}
        <button type="button" title="Each file gets a tab, and all of them show the same signals and the same time" onClick={() => openTogether(all)}><Icon name="layers" /> Open with same signals</button>
      </>}
      {mine && <><MoveSelect label="Move the selected files to" folders={folders} inFolder={files.some((m) => m.folder_id)} spaces={ready ? targets : []} disabled={busy} newFolder={newFolder}
        move={(to) => act('folder_id' in to ? 'folder' : 'move', to)} />
      {files.every((m) => m.keep)
        ? <button type="button" disabled={busy} title="They are deleted again when nobody opens them" onClick={() => act('release')}><Icon name="pin" /> Do not keep</button>
        : <button type="button" disabled={busy || !ready} title={`They are not deleted when nobody opens them${keeping ? '' : '. Only for members'}`} onClick={() => (keeping ? act('keep') : openMembership('keep'))}><Icon name="pin" /> Keep</button>}
      <button type="button" disabled={busy || !ready} onClick={() => act('check')}><Icon name="checks" /> Check again</button>
      <button type="button" className="danger" disabled={busy} onClick={() => act('delete')}><Icon name="trash" /> Delete</button></>}
      <button type="button" onClick={clear}>Clear selection</button>
    </div>
  )
}
