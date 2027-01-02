import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type CSSProperties, type DragEvent, type FormEvent, type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { Folder, FolderColor, Measurement, Workspace } from '../../api/types'
import { Dialog, Icon, IconButton, Notice } from '../../shared/ui'
import { allTags, COLORS, colorOf, dropped, isDragged, readTags } from './folders'
import { recordings, refreshFiles } from './Trash'

const colored = (f: Pick<Folder, 'color'>) => ({ '--folder': colorOf(f) }) as CSSProperties
export const FolderIcon = ({ of, size = 18 }: { of: Pick<Folder, 'color'>; size?: number }) => <span className="folder-icon" style={colored(of)}><Icon name="folder" size={size} /></span>
export const FolderTag = ({ of, open }: { of: Folder; open: () => void }) => <button type="button" className="tag folder" title={`In the folder “${of.name}”. Click to open it`} onClick={open}><FolderIcon of={of} size={13} />{of.name}</button>

/** Something that recordings can be dropped on. */
export function DropPlace({ className = '', put, children }: { className?: string; put: ((ids: string[]) => void) | null; children: ReactNode }) {
  const [over, setOver] = useState(false)
  const on = (e: DragEvent) => { if (put && isDragged(e.dataTransfer)) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setOver(true) } }
  return (
    <div className={`${className} ${over ? 'over' : ''}`} onDragEnter={on} onDragOver={on}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={(e) => { if (!put || !isDragged(e.dataTransfer)) return; e.preventDefault(); e.stopPropagation(); setOver(false); put(dropped(e.dataTransfer)) }}>{children}</div>
  )
}

/** Always the first one. It is a workspace, but looks like a folder, because it is there to be opened in the same way. */
export const ExamplesCard = ({ space, open }: { space: Workspace; open: () => void }) => (
  <li style={colored({ color: 'grey' })}>
    <div className="folder-card">
      <button type="button" title="Sample recordings with videos, for evaluation. They are available to everyone and cannot be changed or deleted" onClick={open}>
        <FolderIcon of={{ color: 'grey' }} size={26} />
        <span><b className="name">{space.name}</b><span className="muted small">{recordings(space.recordings)}, for everyone</span></span>
      </button>
      <span className="pinned" title="Always here"><Icon name="pin" /></span>
    </div>
  </li>
)

interface Props { pinned: ReactNode; folders: Folder[]; all: Folder[]; files: Measurement[]; tag: string | null; setTag: (tag: string | null) => void; open: (f: Folder) => void; edit: ((f: Folder) => void) | null; put: (ids: string[], f: Folder) => void }
/** The folders of a workspace, and `pinned` before them. `folders` are those that fit to the search and the tag. */
export function Folders({ pinned, folders, all, files, tag, setTag, open, edit, put }: Props) {
  const tags = allTags(all)
  if (!all.length && !pinned) return null
  const inside = new Map<string | null, Measurement[]>()
  for (const m of files) inside.set(m.folder_id, [...inside.get(m.folder_id) ?? [], m])
  return (
    <section className="folders" aria-label="Folders">
      {tags.length > 0 && (
        <div className="folder-tags" role="group" aria-label="Tags">
          <span className="muted small">Tags</span>
          {tags.map((x) => <button key={x} type="button" className="tag" aria-pressed={x === tag} title={x === tag ? 'Show all folders again' : `Show only what has the tag “${x}”`} onClick={() => setTag(x === tag ? null : x)}>{x}</button>)}
        </div>
      )}
      <ul>
        {pinned}
        {folders.map((f) => {
          const content = inside.get(f.id) ?? []
          const live = [...new Set(content.flatMap((m) => m.live))]
          return (
            <li key={f.id} style={colored(f)}>
              <DropPlace className="folder-card" put={edit && ((ids) => put(ids, f))}>
                <button type="button" title={`Open the folder “${f.name}”`} onClick={() => open(f)}>
                  <FolderIcon of={f} size={26} />
                  <span><b className="name">{f.name}</b><span className="muted small">{recordings(content.length)}</span></span>
                </button>
                {live.length > 0 && <span className="tag live" title={`${live.join(', ')} collaborate${live.length === 1 ? 's' : ''} here`}><Icon name="live" size={13} />{live.length}</span>}
                {edit && <IconButton icon="edit" label={`Change the folder ${f.name}`} onClick={() => edit(f)} />}
                {f.tags.length > 0 && <div className="tags">{f.tags.map((x) => <span key={x} className="tag">{x}</span>)}</div>}
              </DropPlace>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** A new folder, or one that is changed. `done` gets the folder, or null when it was deleted. */
export function FolderDialog({ of, workspace, all, onClose, done }: { of: Folder | 'new' | null; workspace: string; all: Folder[]; onClose: () => void; done: (f: Folder | null) => void }) {
  const old = of === 'new' ? null : of
  return (
    <Dialog title={old ? `Folder “${old.name}”` : 'New folder'} open={of !== null} onClose={onClose} className="folder-dialog">
      <Content key={old?.id} old={old} workspace={workspace} all={all} close={onClose} done={done} />
    </Dialog>
  )
}

function Content({ old, workspace, all, close, done }: { old: Folder | null; workspace: string; all: Folder[]; close: () => void; done: (f: Folder | null) => void }) {
  const client = useQueryClient()
  const [name, setName] = useState(old?.name ?? '')
  // The first color that no other folder has, so that new ones can be told apart at once
  const [color, setColor] = useState<FolderColor>(old?.color ?? COLORS.slice(1).find((c) => !all.some((f) => f.color === c.id))?.id ?? 'grey')
  const [tags, setTags] = useState(old?.tags.join(', ') ?? '')
  const refresh = async () => { await client.invalidateQueries({ queryKey: ['folders'] }) }
  const save = useMutation({
    mutationFn: () => { const x = { name, color, tags: readTags(tags) }; return old ? api.changeFolder({ id: old.id, ...x }) : api.createFolder(workspace, x) },
    onSuccess: async (f) => { await refresh(); close(); done(f) },
  })
  const remove = useMutation({ mutationFn: () => api.removeFolder(old!.id), onSuccess: async () => { await Promise.all([refresh(), refreshFiles()]); close(); done(null) } })
  const known = allTags(all).filter((x) => !readTags(tags).some((y) => y.toLowerCase() === x.toLowerCase()))
  const submit = (e: FormEvent) => { e.preventDefault(); if (name.trim()) save.mutate() }
  const error = save.error ?? remove.error
  return (
    <form className="folder-form" onSubmit={submit}>
      <label>Name <input value={name} maxLength={80} placeholder="For example a test, a vehicle or a week" onChange={(e) => { setName(e.target.value); save.reset() }} /></label>
      <fieldset>
        <legend>Color</legend>
        {COLORS.map((c) => (
          <label key={c.id} title={c.name} style={colored({ color: c.id })}>
            <input type="radio" name="color" className="sr-only" aria-label={c.name} checked={c.id === color} onChange={() => setColor(c.id)} />
            <i>{c.id === color && <Icon name="check" size={14} />}</i>
          </label>
        ))}
        <span className="muted">{COLORS.find((c) => c.id === color)!.name}</span>
      </fieldset>
      <label>Tags <input value={tags} placeholder="With commas between them, such as winter, ABS" onChange={(e) => { setTags(e.target.value); save.reset() }} /></label>
      {known.length > 0 && <div className="folder-tags"><span className="muted small">Used here</span>{known.map((x) => <button key={x} type="button" className="tag" title={`Add the tag “${x}”`} onClick={() => setTags([...readTags(tags), x].join(', '))}>{x}</button>)}</div>}
      <p className="muted small">The folder is visible to everyone with access to this workspace.</p>
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {old ? <button type="button" className="danger" disabled={remove.isPending} title="The recordings in it stay in the workspace" onClick={() => { if (confirm(`Delete the folder “${old.name}”? Its recordings stay in the workspace.`)) remove.mutate() }}>Delete folder</button> : <span />}
        <button type="submit" className="primary" disabled={!name.trim() || save.isPending}>{old ? 'Save' : 'Create'}</button>
      </footer>
    </form>
  )
}
