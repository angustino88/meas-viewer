import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Workspace } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { Icon } from '../../shared/ui'
import { recordings } from '../files/Trash'
import { MembersOnly } from '../membership/Membership'
import { useMay } from '../membership/state'
import { EVERYONE, examplesOf, placeAddress } from './spaces'

/** Chooses the workspace whose recordings are listed, and makes new ones. `shared` counts the recordings outside of them. */
export function SpaceMenu({ spaces, current, shared, openTrash }: { spaces: Workspace[]; current: Workspace | typeof EVERYONE; shared: number; openTrash: () => void }) {
  const [open, setOpen] = useState(false)
  const more = useMay('workspaces')
  const pick = (id: string) => { location.hash = placeAddress(id); setOpen(false) }
  const news = spaces.filter((w) => w.is_new && w !== current)
  const own = spaces.filter((w) => w.mine)
  const examples = examplesOf(spaces)
  const others = spaces.filter((w) => !w.mine && w.role !== 'owner' && w !== examples)
  const looked = spaces.filter((w) => !w.mine && w.role === 'owner')
  const row = (w: Workspace) => (
    <Row key={w.id} name={w.name} on={w === current} isNew={w.is_new && w !== current} pick={() => pick(w.id)}
      about={!w.mine ? `${w.owner}${w.role === 'owner' ? '' : w.role === 'edit' ? ', can edit' : ', view only'}` : w.members ? `Shared with ${w.members}` : ''}
      size={`${recordings(w.recordings)}, ${formatBytes(w.size_bytes)}`} />
  )
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={420} button={
      <h2><button type="button" className="space-button" aria-expanded={open} title={news.length ? `New for you: ${news.map((w) => w.name).join(', ')}` : 'Choose a workspace'} onClick={() => setOpen(!open)}>
        <span className="name">{current === EVERYONE ? 'Shared with everyone' : current.name}</span><Icon name="down" />{news.length > 0 && <span className="tag new">{news.length} new</span>}
      </button></h2>
    }>
      <div className="space-menu">
        {examples && <ul className="pinned"><Row name={examples.name} pinned on={examples === current} pick={() => pick(examples.id)} about="For everyone, view only" size={recordings(examples.recordings)} /></ul>}
        <h3>My workspaces</h3>
        <ul>{own.map(row)}</ul>
        {others.length > 0 && <><h3>Shared with me</h3><ul>{others.map(row)}</ul></>}
        {looked.length > 0 && <><h3>Open as an administrator</h3><ul>{looked.map(row)}</ul></>}
        {(shared > 0 || current === EVERYONE) && (
          <ul className="apart"><Row name="Shared with everyone" on={current === EVERYONE} pick={() => pick(EVERYONE)} about="" size={recordings(shared)} /></ul>
        )}
        {more ? <New done={pick} /> : <MembersOnly about="workspaces">Members can have several workspaces, for example one for each project.</MembersOnly>}
        <button type="button" className="trash-button" onClick={() => { setOpen(false); openTrash() }}><Icon name="trash" /> Recently deleted</button>
      </div>
    </Popup>
  )
}

const Row = ({ name, about, size, on, isNew = false, pinned = false, pick }: { name: string; about: string; size: string; on: boolean; isNew?: boolean; pinned?: boolean; pick: () => void }) => (
  <li>
    <button type="button" aria-current={on || undefined} onClick={pick}>
      <span className="tick">{on && <Icon name="check" size={14} />}</span>
      <span className="name" title={name}>{pinned && <Icon name="pin" size={14} />}{name}</span>
      {isNew && <span className="tag new">New</span>}
      {about && <span className="muted small about" title={about}>{about}</span>}
      <span className="muted small">{size}</span>
    </button>
  </li>
)

function New({ done }: { done: (id: string) => void }) {
  const client = useQueryClient()
  const [name, setName] = useState('')
  const create = useMutation({
    mutationFn: () => api.createWorkspace(name),
    onSuccess: async (w) => { await client.invalidateQueries({ queryKey: ['workspaces'] }); done(w.id) },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (name.trim()) create.mutate() }
  return (
    <form onSubmit={submit}>
      <input aria-label="Name of the new workspace" placeholder="New workspace, for example a project" maxLength={80} value={name} onChange={(e) => { setName(e.target.value); create.reset() }} />
      <button type="submit" disabled={!name.trim() || create.isPending}>Create</button>
      {create.error && <p className="error-text" role="alert">{create.error.message}</p>}
    </form>
  )
}
