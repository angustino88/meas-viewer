import type { Folder, Workspace } from '../../api/types'

/** Where recordings can go: into a folder of the same workspace, or to another workspace. */
export type Target = { folder_id: string } | { workspace_id: string }

interface Props { label: string; folders: Folder[]; inFolder: boolean; spaces: Workspace[]; disabled: boolean; autoFocus?: boolean; move: (to: Target) => void; newFolder: () => void }
export function MoveSelect({ label, folders, inFolder, spaces, disabled, autoFocus, move, newFolder }: Props) {
  const pick = (value: string) => {
    if (value === 'new') return newFolder()
    const [kind, id] = value.split(' ') as [string, string]
    move(kind === 'folder' ? { folder_id: id } : { workspace_id: id })
  }
  return (
    <select aria-label={label} value="" disabled={disabled} autoFocus={autoFocus} onChange={(e) => pick(e.target.value)}>
      <option value="" disabled>Move to</option>
      <optgroup label="Folder">
        {folders.map((f) => <option key={f.id} value={`folder ${f.id}`}>{f.name}</option>)}
        {inFolder && <option value="folder ">No folder</option>}
        <option value="new">New folder…</option>
      </optgroup>
      {spaces.length > 0 && <optgroup label="Other workspace">{spaces.map((w) => <option key={w.id} value={`space ${w.id}`}>{w.name}{!w.mine && ` (${w.owner})`}</option>)}</optgroup>}
    </select>
  )
}
