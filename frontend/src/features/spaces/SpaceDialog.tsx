import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { LinkAccess, PersonRow, Workspace } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { formatBytes } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { offerUndo } from '../files/Trash'
import { useMe } from '../login/Login'
import { MembersOnly } from '../membership/Membership'
import { useMay } from '../membership/state'
import { KnowledgeDialog } from '../assistant/KnowledgeDialog'
import { AccessKeysDialog } from './AccessKeys'
import { LearnedDialog } from './LearnedDialog'
import { canEdit, choose, joinAddress, linkTo, placeAddress, useChosen } from './spaces'

/** Name, people and end of a workspace. Its owner and administrators can change them, others can leave. `people` are suggested as a new owner. */
export function SpaceDialog({ space, open, onClose, people }: { space: Workspace; open: boolean; onClose: () => void; people?: PersonRow[] }) {
  return (
    <Dialog title={`Workspace “${space.name}”`} open={open} onClose={onClose} className="space-dialog">
      <Content key={space.id} space={space} done={onClose} people={people} />
    </Dialog>
  )
}

function Content({ space, done, people }: { space: Workspace; done: () => void; people?: PersonRow[] }) {
  const client = useQueryClient()
  const me = useMe().data?.user
  const admin = me?.role === 'admin'
  const mine = space.role === 'owner' // as the owner or as an administrator
  const sharing = useMay('share') && mine
  const [name, setName] = useState(space.name)
  const [username, setUsername] = useState('')
  const [edit, setEdit] = useState(false)
  const [heir, setHeir] = useState('')
  const [listing, setListing] = useState(false)
  const [knowing, setKnowing] = useState(false)
  const [center, setCenter] = useState(false)
  const [keys, setKeys] = useState(false)
  const members = useQuery({ queryKey: ['members', space.id], queryFn: () => api.members(space.id), staleTime: 0 })
  const refreshAll = (...kinds: string[]) => Promise.all(kinds.map((kind) => client.invalidateQueries({ queryKey: [kind] })))
  const refresh = () => refreshAll('members', 'workspaces', 'report')

  const rename = useMutation({ mutationFn: () => api.renameWorkspace(space.id, name), onSuccess: (w) => { setName(w.name); return refresh() } })
  const share = useMutation({ mutationFn: (x: { username: string; can_edit: boolean }) => api.shareWorkspace(space.id, x.username, x.can_edit), onSettled: refresh })
  const remove = useMutation({ mutationFn: (user: string) => api.removeMember(space.id, user), onSettled: refresh })
  const end = useMutation({
    mutationFn: () => (mine ? api.removeWorkspace(space.id) : api.removeMember(space.id, me!.id)),
    onSuccess: () => {
      if (mine) offerUndo(`“${space.name}” was deleted.`, () => api.restoreWorkspace(space.id))
      done()
      return refreshAll('workspaces', 'measurements', 'usage', 'trash', 'report') // it has no members to ask for any more
    },
  })
  const pass = useMutation({
    mutationFn: () => api.changeOwner(space.id, heir),
    onSuccess: (w) => {
      if (useChosen.getState().id === space.id) choose(w.id) // the content of a first workspace goes to a new one
      done()
      return refreshAll('members', 'workspaces', 'measurements', 'usage', 'report')
    },
  })
  const found = useQuery({ queryKey: ['people', username.trim()], queryFn: () => api.people(username), enabled: username.trim().length > 1, placeholderData: (before) => before })
  const offered = username.trim().length > 1 ? found.data?.filter((x) => !members.data?.some((y) => y.username === x.username) && x.name !== space.owner) ?? [] : []
  const error = pass.error ?? rename.error ?? share.error ?? remove.error ?? end.error ?? members.error

  const add = (e: FormEvent) => { e.preventDefault(); if (username.trim()) share.mutate({ username, can_edit: edit }, { onSuccess: () => setUsername('') }) }
  const passOn = (e: FormEvent) => {
    e.preventDefault()
    const first = space.first ? ` This is the first workspace of ${space.owner}, which everybody needs, so its content goes to a new workspace.` : ''
    if (heir.trim() && confirm(`Make ${heir.trim()} the owner of “${space.name}”? It will count for the storage limit of this person. ${space.owner} can still edit it.${first}`)) pass.mutate()
  }
  const save = (e: FormEvent) => { e.preventDefault(); if (name.trim() && name !== space.name) rename.mutate() }
  function finish() {
    const n = space.recordings
    const question = mine
      ? `Delete “${space.name}”${n ? ` with ${n} recording${n === 1 ? '' : 's'} (${formatBytes(space.size_bytes)})` : ''}, its DBC and ARXML files and displays?${space.members ? ' The people you share it with lose them too.' : ''} You can restore it for some days.`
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
        <li><span className="name">{space.owner}{space.mine && ' (you)'}</span><span className="muted">Owner</span></li>
        {members.data?.map((x) => (
          <li key={x.user_id}>
            <span className="name" title={x.username}>{x.name}{x.user_id === me?.id && ' (you)'} <span className="muted small">{x.username}</span></span>
            {mine ? (
              <>
                {sharing ? <RoleSelect label={`What ${x.name} can do`} edit={x.can_edit} set={(can_edit) => share.mutate({ username: x.username, can_edit })} /> : <span className="muted">{x.can_edit ? 'Can edit' : 'Can view'}</span>}
                <IconButton icon="close" label={`Stop sharing with ${x.name}`} onClick={() => remove.mutate(x.user_id)} />
              </>
            ) : <span className="muted">{x.can_edit ? 'Can edit' : 'Can view'}</span>}
          </li>
        ))}
      </ul>
      {mine && !sharing && <MembersOnly about="share">Only members can share a workspace.</MembersOnly>}
      {sharing && (
        <>
          <form onSubmit={add}>
            <input aria-label="Name of the person" placeholder="Name or user name of a person" autoComplete="off" value={username} onChange={(e) => { setUsername(e.target.value); share.reset() }} />
            <RoleSelect label="What this person can do" edit={edit} set={setEdit} />
            <button type="submit" className="primary" disabled={!username.trim() || share.isPending}>Share</button>
          </form>
          {offered.length > 0 && (
            <ul className="people" aria-label="People with this name">
              {offered.map((x) => <li key={x.username}><button type="button" disabled={share.isPending} title={`Share with ${x.name}`} onClick={() => share.mutate({ username: x.username, can_edit: edit }, { onSuccess: () => setUsername('') })}><Icon name="plus" size={14} /><b>{x.name}</b><span className="muted small name">{x.username}</span></button></li>)}
            </ul>
          )}
          <p className="muted small">They must have signed in here once. Who can edit may also upload, move and delete recordings. Everything in this workspace counts for {space.mine ? 'your storage limit' : `the storage limit of ${space.owner}`}.</p>
        </>
      )}
      <SpaceLink space={space} mine={mine} sharing={sharing} refresh={refresh} />
      {admin && (
        <>
          <h3>Change the owner</h3>
          <form onSubmit={passOn}>
            <input aria-label="User name of the new owner" list="people" placeholder="User name of the new owner" value={heir} onChange={(e) => { setHeir(e.target.value); pass.reset() }} />
            <datalist id="people">{people?.map((p) => <option key={p.id} value={p.username}>{p.name}</option>)}</datalist>
            <button type="submit" disabled={!heir.trim() || pass.isPending}>Make owner</button>
          </form>
        </>
      )}
      <div className="space-lists">
        <button type="button" title="Documents, solved cases and rules. Everybody here can search them, and the assistant uses them" onClick={() => setKnowing(true)}>Knowledge</button>
        {me && me.role !== 'visitor' && <button type="button" onClick={() => setCenter(true)}>Knowledge Center</button>}
        {center && <KnowledgeDialog space={space} edit={canEdit(space)} open start={{ show: 'center' }} onClose={() => setCenter(false)} />}
        <KnowledgeDialog space={space} edit={canEdit(space)} open={knowing} onClose={() => setKnowing(false)} />
        <button type="button" title="What people here have confirmed about signals, and what is suggested to everybody" onClick={() => setListing(true)}>Learned signals</button>
        <LearnedDialog space={space} open={listing} onClose={() => setListing(false)} />
        {canEdit(space) && <button type="button" title="With a key, a program can upload recordings, for example a test bench" onClick={() => setKeys(true)}>Access keys</button>}
        <AccessKeysDialog space={space} open={keys} onClose={() => setKeys(false)} />
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {mine && space.first
          ? <span className="muted small">This is {space.mine ? 'your first workspace' : `the first workspace of ${space.owner}`}, so it cannot be deleted.</span>
          : <button type="button" className="danger" disabled={end.isPending} onClick={finish}>{mine ? 'Delete workspace' : 'Leave workspace'}</button>}
      </footer>
    </div>
  )
}

/** Without access, somebody with the link can ask for it. The owner can also let everybody in who has it. */
function SpaceLink({ space, mine, sharing, refresh }: { space: Workspace; mine: boolean; sharing: boolean; refresh: () => Promise<unknown> }) {
  const [copied, setCopied] = useState<string | null>(null) // or the link itself, when it could not be copied
  const set = useMutation({ mutationFn: (access: LinkAccess) => api.setLink(space.id, access), onSuccess: () => { setCopied(null); return refresh() } })
  const access: LinkAccess = !space.link_key ? 'off' : space.link_edit ? 'edit' : 'view'
  const link = linkTo(space.link_key ? joinAddress(space) : placeAddress(space.id))
  return (
    <>
      <h3>Link</h3>
      <div className="space-link">
        {(sharing || (mine && access !== 'off')) && (
          <select aria-label="Who can open the link" value={access} disabled={set.isPending} onChange={(e) => set.mutate(e.target.value as LinkAccess)}>
            <option value="off">Only the people above can open it</option>
            <option value="view" disabled={!sharing}>Everybody who signs in with it can view</option>
            <option value="edit" disabled={!sharing}>Everybody who signs in with it can edit</option>
          </select>
        )}
        <button type="button" onClick={() => void copyText(link).then((ok) => setCopied(ok ? '' : link))}><Icon name="copy" /> {copied === '' ? 'Link copied' : 'Copy link'}</button>
      </div>
      {copied && <input readOnly aria-label="Link to this workspace" value={copied} onFocus={(e) => e.target.select()} />}
      <p className="muted small">{access === 'off' ? (sharing ? 'Others can ask for access when they open it.' : 'It only opens for the people above.') : 'Who opens it is added to the people above. When you switch it off, the link never works again, but the people stay.'}</p>
      {set.error && <Notice tone="error">{set.error.message}</Notice>}
    </>
  )
}

const RoleSelect = ({ label, edit, set }: { label: string; edit: boolean; set: (edit: boolean) => void }) => (
  <select aria-label={label} value={edit ? 'edit' : 'view'} onChange={(e) => set(e.target.value === 'edit')}>
    <option value="view">Can view</option>
    <option value="edit">Can edit</option>
  </select>
)
