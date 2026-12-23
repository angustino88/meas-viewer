import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Workspace } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { offerUndo } from '../files/Trash'
import { useMe } from '../login/Login'

/** Name, people and end of a workspace. Only its owner can change them, others can leave. */
export function SpaceDialog({ space, open, onClose }: { space: Workspace; open: boolean; onClose: () => void }) {
  return (
    <Dialog title={`Workspace “${space.name}”`} open={open} onClose={onClose} className="space-dialog">
      <Content key={space.id} space={space} done={onClose} />
    </Dialog>
  )
}

function Content({ space, done }: { space: Workspace; done: () => void }) {
  const client = useQueryClient()
  const me = useMe().data?.user
  const mine = space.role === 'owner'
  const [name, setName] = useState(space.name)
  const [username, setUsername] = useState('')
  const [edit, setEdit] = useState(false)
  const members = useQuery({ queryKey: ['members', space.id], queryFn: () => api.members(space.id), staleTime: 0 })
  const refreshAll = (...kinds: string[]) => Promise.all(kinds.map((kind) => client.invalidateQueries({ queryKey: [kind] })))
  const refresh = () => refreshAll('members', 'workspaces')

  const rename = useMutation({ mutationFn: () => api.renameWorkspace(space.id, name), onSuccess: (w) => { setName(w.name); return refresh() } })
  const share = useMutation({ mutationFn: (x: { username: string; can_edit: boolean }) => api.shareWorkspace(space.id, x.username, x.can_edit), onSettled: refresh })
  const remove = useMutation({ mutationFn: (user: string) => api.removeMember(space.id, user), onSettled: refresh })
  const end = useMutation({
    mutationFn: () => (mine ? api.removeWorkspace(space.id) : api.removeMember(space.id, me!.id)),
    onSuccess: () => {
      if (mine) offerUndo(`“${space.name}” was deleted.`, () => api.restoreWorkspace(space.id))
      done()
      return refreshAll('workspaces', 'measurements', 'usage', 'trash') // it has no members to ask for any more
    },
  })
  const error = rename.error ?? share.error ?? remove.error ?? end.error ?? members.error

  const add = (e: FormEvent) => { e.preventDefault(); if (username.trim()) share.mutate({ username, can_edit: edit }, { onSuccess: () => setUsername('') }) }
  const save = (e: FormEvent) => { e.preventDefault(); if (name.trim() && name !== space.name) rename.mutate() }
  function finish() {
    const n = space.recordings
    const question = mine
      ? `Delete “${space.name}”${n ? ` with ${n} recording${n === 1 ? '' : 's'} (${formatBytes(space.size_bytes)})` : ''}, its DBC files and displays?${space.members ? ' The people you share it with lose them too.' : ''} You can restore it for some days.`
      : `Leave “${space.name}”? Only ${space.owner} can add you again.`
    if (confirm(question)) end.mutate()
  }

  return (
    <div className="space-settings">
      {mine && (
        <form onSubmit={save}>
          <label>Name <input value={name} maxLength={80} onChange={(e) => { setName(e.target.value); rename.reset() }} /></label>
          <button type="submit" disabled={!name.trim() || name === space.name || rename.isPending}>Rename</button>
        </form>
      )}
      <h3>Who can open it</h3>
      {!members.data && !members.error && <Spinner label="Loading" />}
      <ul>
        <li><span className="name">{space.owner}{mine && ' (you)'}</span><span className="muted">Owner</span></li>
        {members.data?.map((x) => (
          <li key={x.user_id}>
            <span className="name" title={x.username}>{x.name}{x.user_id === me?.id && ' (you)'} <span className="muted small">{x.username}</span></span>
            {mine ? (
              <>
                <RoleSelect label={`What ${x.name} can do`} edit={x.can_edit} set={(can_edit) => share.mutate({ username: x.username, can_edit })} />
                <IconButton icon="close" label={`Stop sharing with ${x.name}`} onClick={() => remove.mutate(x.user_id)} />
              </>
            ) : <span className="muted">{x.can_edit ? 'Can edit' : 'Can view'}</span>}
          </li>
        ))}
      </ul>
      {mine && (
        <>
          <form onSubmit={add}>
            <input aria-label="User name of the person" placeholder="User name, such as ann@example.com" value={username} onChange={(e) => { setUsername(e.target.value); share.reset() }} />
            <RoleSelect label="What this person can do" edit={edit} set={setEdit} />
            <button type="submit" className="primary" disabled={!username.trim() || share.isPending}>Share</button>
          </form>
          <p className="muted small">They must have signed in here once. Who can edit may also upload, move and delete recordings. Everything in this workspace counts for your storage limit.</p>
        </>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {mine && space.first
          ? <span className="muted small">This is your first workspace, so it cannot be deleted.</span>
          : <button type="button" className="danger" disabled={end.isPending} onClick={finish}>{mine ? 'Delete workspace' : 'Leave workspace'}</button>}
      </footer>
    </div>
  )
}

const RoleSelect = ({ label, edit, set }: { label: string; edit: boolean; set: (edit: boolean) => void }) => (
  <select aria-label={label} value={edit ? 'edit' : 'view'} onChange={(e) => set(e.target.value === 'edit')}>
    <option value="view">Can view</option>
    <option value="edit">Can edit</option>
  </select>
)
