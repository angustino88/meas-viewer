import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect } from 'react'
import { create } from 'zustand'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import { formatBytes } from '../../shared/format'
import { Dialog, FormatBadge, Icon, Notice, Spinner } from '../../shared/ui'
import { also } from '../spaces/spaces'

/** What was deleted last, for some seconds. */
export const useUndo = create<{ text: string; undo: (() => Promise<unknown>) | null }>()(() => ({ text: '', undo: null }))
export const offerUndo = (text: string, undo: () => Promise<unknown>) => useUndo.setState({ text, undo })

export const refreshFiles = () => Promise.all(['measurements', 'folders', 'usage', 'workspaces', 'trash', 'report'].map((key) => queryClient.invalidateQueries({ queryKey: [key] })))
export const recordings = (n: number) => `${n} recording${n === 1 ? '' : 's'}`

/** Restores recordings. Those that cannot be restored are named in the error. */
export async function restore(ids: string[]) {
  const { problems } = await api.bulk(ids, 'restore')
  if (problems.length) throw new Error(problems.map((x) => `${x.filename ?? 'A recording'}: ${x.detail}`).join(' '))
}

export function UndoBar() {
  const { text, undo } = useUndo()
  const close = () => { useUndo.setState({ undo: null }); run.reset() }
  const run = useMutation({ mutationFn: () => undo!(), onSuccess: close, onSettled: refreshFiles })
  useEffect(() => {
    if (!undo || run.isPending || run.error) return
    const timer = setTimeout(close, 12_000)
    return () => clearTimeout(timer)
  }, [undo, run.isPending, run.error])
  if (!undo) return null
  return (
    <div className="undo" role="status">
      <span className="name">{run.error ? run.error.message : text}</span>
      {!run.error && <button type="button" disabled={run.isPending} onClick={() => run.mutate()}><Icon name="undo" /> Undo</button>}
      <button type="button" onClick={close}>Close</button>
    </div>
  )
}

export const TrashDialog = ({ open, onClose }: { open: boolean; onClose: () => void }) => (
  <Dialog title="Recently deleted" open={open} onClose={onClose} className="trash-dialog"><Content /></Dialog>
)

const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

function Content() {
  const client = useQueryClient()
  const trash = useQuery({ queryKey: ['trash'], queryFn: () => api.trash(also()), staleTime: 0 })
  const act = useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: () => { void client.invalidateQueries({ queryKey: ['trash'] }); return refreshFiles() } })
  if (trash.error) return <Notice tone="error">{trash.error.message}</Notice>
  if (!trash.data) return <Spinner label="Loading" />
  const { days, workspaces, recordings: files } = trash.data
  const removeAll = async () => {
    for (const w of workspaces) await api.purgeWorkspace(w.id)
    if (files.length) await api.bulk(files.map((m) => m.id), 'remove')
  }
  const row = (id: string, badge: ReactNode, name: string, about: string, gone: string, back: () => Promise<unknown>, remove: () => Promise<unknown>) => (
    <li key={id}>
      {badge}
      <div><b className="name" title={name}>{name}</b><div className="muted small">{about}</div></div>
      <span className="muted small" title="Permanently deleted after this date">until {date(gone)}</span>
      <button type="button" disabled={act.isPending} onClick={() => act.mutate(back)}>Restore</button>
      <button type="button" className="danger" disabled={act.isPending} onClick={() => { if (confirm(`Delete “${name}” for good? This cannot be undone.`)) act.mutate(remove) }}>Delete now</button>
    </li>
  )
  return (
    <div className="trash">
      <p>What is deleted can be restored for {days} days, or shorter when the disk is almost full. It does not count for the storage limit.</p>
      {!workspaces.length && !files.length && <p className="empty">No deletions in the last {days} days.</p>}
      <ul>
        {workspaces.map((w) => row(w.id, <span className="format"><Icon name="layout" size={15} /> Workspace</span>, w.name,
          `${recordings(w.recordings)}, ${formatBytes(w.size_bytes)}, deleted ${date(w.trashed_at)}`, w.gone_at, () => api.restoreWorkspace(w.id), () => api.purgeWorkspace(w.id)))}
        {files.map((m) => row(m.id, <FormatBadge format={m.format} />, m.filename,
          `${m.workspace}, ${formatBytes(m.size_bytes)}, deleted ${date(m.trashed_at)}${m.trashed_by ? ` by ${m.trashed_by}` : ''}`, m.gone_at, () => restore([m.id]), () => api.bulk([m.id], 'remove')))}
      </ul>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
      {workspaces.length + files.length > 1 && (
        <footer><button type="button" className="danger" disabled={act.isPending} onClick={() => { if (confirm('Permanently delete all items in this list? This cannot be undone.')) act.mutate(removeAll) }}>Delete all now</button></footer>
      )}
    </div>
  )
}
