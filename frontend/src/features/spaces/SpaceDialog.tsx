import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { LinkAccess, TeamAccess, Workspace } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { formatBytes } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { offerUndo } from '../files/Trash'
import { useMe } from '../login/Login'
import { FindPerson } from '../teams/FindPerson'
import { useMay, useTeams } from '../teams/state'
import { TeamsOnly } from '../teams/TeamWindow'
import { KnowledgeDialog } from '../assistant/KnowledgeDialog'
import { AccessKeysDialog } from './AccessKeys'
import { LearnedDialog } from './LearnedDialog'
import { TeamAccessSelect } from './SpaceMenu'
import { canEdit, choose, joinAddress, linkTo, placeAddress, useChosen } from './spaces'

/** Name, people and end of a workspace. Its owners and administrators can change them, others can leave. */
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
  const admin = me?.role === 'admin'
  const mine = space.role === 'owner' // as an owner or as an administrator
  const ofTeam = space.team_id !== null
  const sharing = useMay('share') && mine && ofTeam
  const inside = ofTeam && space.team_id === me?.team?.id
  const [name, setName] = useState(space.name)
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
  const open = useMutation({ mutationFn: (access: TeamAccess) => api.setTeamAccess(space.id, access), onSettled: refresh })
  const teams = useTeams(admin)
  const others = teams.data?.filter((x) => x.id !== space.team_id) ?? []
  const end = useMutation({
    mutationFn: () => (mine ? api.removeWorkspace(space.id) : api.removeMember(space.id, me!.id)),
    onSuccess: () => {
      if (mine) offerUndo(`“${space.name}” was deleted.`, () => api.restoreWorkspace(space.id))
      done()
      return refreshAll('workspaces', 'measurements', 'usage', 'trash', 'report') // it has no members to ask for any more
    },
  })
  const pass = useMutation({
    mutationFn: () => api.giveToTeam(space.id, heir),
    onSuccess: (w) => {
      if (useChosen.getState().id === space.id) choose(w.id) // the content of My workspace goes to a new one
      done()
      return refreshAll('members', 'workspaces', 'measurements', 'usage', 'report')
    },
  })
  const error = open.error ?? pass.error ?? rename.error ?? share.error ?? remove.error ?? end.error ?? members.error

  const passOn = (e: FormEvent) => {
    e.preventDefault()
    const team = others.find((x) => x.id === heir)
    const what = ofTeam ? `It will count toward the storage of this team. Members of ${space.owner} lose access unless they were added individually.` : `This is the personal workspace of ${space.owner}. Its content is moved to a new workspace of the team, which ${space.owner} can still edit.`
    if (team && confirm(`Transfer “${space.name}” to ${team.name}? ${what}`)) pass.mutate()
  }
  const save = (e: FormEvent) => { e.preventDefault(); if (name.trim() && name !== space.name) rename.mutate() }
  function finish() {
    const n = space.recordings
    const question = mine
      ? `Delete “${space.name}”${n ? ` with ${n} recording${n === 1 ? '' : 's'} (${formatBytes(space.size_bytes)})` : ''}, its DBC and ARXML files and displays? All users lose access. The workspace can be restored for a few days.`
      : `Leave “${space.name}”? Only a manager of ${space.owner} or the creator of the workspace can add you again.`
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
      {!ofTeam ? (
        <p className="muted">{space.mine ? 'My workspace is private' : `This is the personal workspace of ${space.owner}`}. To share recordings, move them to a workspace of {space.mine && !me?.team ? 'a team' : 'the team'}.</p>
      ) : (
        <>
          <h3>Access</h3>
          {!members.data && !members.error && <Spinner label="Loading" />}
          <ul>
            <li><span className="name">{space.owner}{inside && ' (your team)'}</span>{mine ? <TeamAccessSelect value={space.team_access} disabled={open.isPending} set={open.mutate} /> : <span className="muted">{space.team_access === 'none' ? 'Selected people' : space.team_access === 'edit' ? 'Can edit' : 'Can view'}</span>}</li>
            {members.data?.map((x) => (
              <li key={x.user_id}>
                <span className="name" title={x.username}>{x.name}{x.user_id === me?.id && ' (you)'} <span className="muted small">{x.username}</span></span>
                {mine ? (
                  <>
                    {sharing ? <RoleSelect label={`Permission of ${x.name}`} edit={x.can_edit} set={(can_edit) => share.mutate({ username: x.username, can_edit })} /> : <span className="muted">{x.can_edit ? 'Can edit' : 'Can view'}</span>}
                    <IconButton icon="close" label={`Stop sharing with ${x.name}`} onClick={() => remove.mutate(x.user_id)} />
                  </>
                ) : <span className="muted">{x.can_edit ? 'Can edit' : 'Can view'}</span>}
              </li>
            ))}
          </ul>
          <p className="muted small">Managers of the team and the creator of the workspace always have full access.</p>
          {mine && !sharing && <TeamsOnly about="share">Sharing a workspace requires a team.</TeamsOnly>}
          {sharing && (
            <>
              <FindPerson action="Share" busy={share.isPending} without={members.data?.map((x) => x.username)} onType={share.reset} pick={(username) => share.mutateAsync({ username, can_edit: edit })}>
                <RoleSelect label="Permission of this person" edit={edit} set={setEdit} />
              </FindPerson>
              <p className="muted small">You can also add members of other teams who have signed in to Meadas at least once. Edit permission includes uploading, moving and deleting recordings. The workspace counts toward the storage of {space.owner}.</p>
            </>
          )}
          <SpaceLink space={space} mine={mine} sharing={sharing} refresh={refresh} />
        </>
      )}
      {admin && others.length > 0 && (
        <>
          <h3>Transfer to another team</h3>
          <form onSubmit={passOn}>
            <select aria-label="Target team" value={heir} onChange={(e) => { setHeir(e.target.value); pass.reset() }}><option value="" disabled>Select a team</option>{others.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
            <button type="submit" disabled={!heir || pass.isPending}>Transfer</button>
          </form>
        </>
      )}
      <div className="space-lists">
        <button type="button" title="Documents, solved cases and rules, searchable by everyone in this workspace and used by the assistant" onClick={() => setKnowing(true)}>Knowledge</button>
        {me && me.role !== 'visitor' && <button type="button" onClick={() => setCenter(true)}>Knowledge Center</button>}
        {center && <KnowledgeDialog space={space} edit={canEdit(space)} open start={{ show: 'center' }} onClose={() => setCenter(false)} />}
        <KnowledgeDialog space={space} edit={canEdit(space)} open={knowing} onClose={() => setKnowing(false)} />
        <button type="button" title="Confirmed meanings of signals, which are suggested to everyone in this workspace" onClick={() => setListing(true)}>Learned signals</button>
        <LearnedDialog space={space} open={listing} onClose={() => setListing(false)} />
        {canEdit(space) && <button type="button" title="With a key, a program can upload recordings, for example a test bench" onClick={() => setKeys(true)}>Access keys</button>}
        <AccessKeysDialog space={space} open={keys} onClose={() => setKeys(false)} />
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {!ofTeam ? <span className="muted small">My workspace cannot be deleted.</span>
          : mine ? <button type="button" className="danger" disabled={end.isPending} onClick={finish}>Delete workspace</button>
            : members.data?.some((x) => x.user_id === me?.id) && <button type="button" className="danger" disabled={end.isPending} onClick={finish}>Leave workspace</button>}
      </footer>
    </div>
  )
}

/** Without access, somebody with the link can ask for it. Its owners can also let everybody in who has it. */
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
          <select aria-label="Access with the link" value={access} disabled={set.isPending} onChange={(e) => set.mutate(e.target.value as LinkAccess)}>
            <option value="off">Only people with access</option>
            <option value="view" disabled={!sharing}>Anyone who signs in with the link can view</option>
            <option value="edit" disabled={!sharing}>Anyone who signs in with the link can edit</option>
          </select>
        )}
        <button type="button" onClick={() => void copyText(link).then((ok) => setCopied(ok ? '' : link))}><Icon name="copy" /> {copied === '' ? 'Link copied' : 'Copy link'}</button>
      </div>
      {copied && <input readOnly aria-label="Link to this workspace" value={copied} onFocus={(e) => e.target.select()} />}
      <p className="muted small">{access === 'off' ? (sharing ? 'Other people can request access when they open the link.' : 'The link works only for people with access.') : 'People who open the link are added to the list above. If you turn the link off, it becomes permanently invalid, but the people keep their access.'}</p>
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
