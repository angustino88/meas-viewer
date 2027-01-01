import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { OthersWorkspace, Workspace } from '../../api/types'
import { formatBytes } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { Icon, Spinner } from '../../shared/ui'
import { recordings } from '../files/Trash'
import { useMe } from '../login/Login'
import { MembersOnly } from '../membership/Membership'
import { useMay } from '../membership/state'
import { EVERYONE, examplesOf, hasWords, libraryAddress, placeAddress } from './spaces'

export const databases = (n: number) => `${n} database${n === 1 ? '' : 's'}`

/** Chooses the workspace whose recordings are listed, and makes new ones. `shared` counts the recordings outside of them. */
export function SpaceMenu({ spaces, current, shared, openTrash }: { spaces: Workspace[]; current: Workspace | typeof EVERYONE; shared: number; openTrash: () => void }) {
  const [open, setOpen] = useState(false)
  const more = useMay('workspaces')
  const pick = (id: string) => { location.hash = placeAddress(id); setOpen(false) }
  const size = (w: OthersWorkspace | Workspace) => `${recordings(w.recordings)}, ${formatBytes(w.size_bytes)}`
  const news = spaces.filter((w) => w.is_new && w !== current)
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={420} button={
      <h2><button type="button" className="space-button" aria-expanded={open} title={news.length ? `New for you: ${news.map((w) => w.name).join(', ')}` : 'Choose a workspace'} onClick={() => setOpen(!open)}>
        <span className="name">{current === EVERYONE ? 'Shared with everyone' : current.name}</span><Icon name="down" />{news.length > 0 && <span className="tag new">{news.length} new</span>}
      </button></h2>
    }>
      <div className="space-menu">
        <Spaces spaces={spaces} current={current} pick={pick} size={size} examplesSize={(w) => recordings(w.recordings)} />
        {(shared > 0 || current === EVERYONE) && (
          <ul className="apart"><Row name="Shared with everyone" on={current === EVERYONE} pick={() => pick(EVERYONE)} about="" size={recordings(shared)} /></ul>
        )}
        {more ? <New done={pick} /> : <MembersOnly about="workspaces">Members can have several workspaces, for example one for each project.</MembersOnly>}
        <button type="button" className="trash-button" onClick={() => { setOpen(false); openTrash() }}><Icon name="trash" /> Recently deleted</button>
      </div>
    </Popup>
  )
}

/** The same menu for the databases, which are in the library of a workspace. */
export function LibraryMenu({ spaces, current }: { spaces: Workspace[]; current: Workspace }) {
  const [open, setOpen] = useState(false)
  const pick = (id: string) => { location.hash = libraryAddress(id); setOpen(false) }
  return (
    <Popup open={open} onClose={() => setOpen(false)} width={420} button={
      <button type="button" className="library-button" aria-expanded={open} title="Choose the workspace whose databases are listed" onClick={() => setOpen(!open)}>
        <span className="name">Library of “{current.name}”</span><Icon name="down" />
      </button>
    }>
      <div className="space-menu">
        <Spaces spaces={spaces} current={current} pick={pick} size={(w) => databases(w.databases)} examplesSize={(w) => databases(w.databases)} />
      </div>
    </Popup>
  )
}

interface Choice { current: Workspace | typeof EVERYONE; pick: (id: string) => void; size: (w: OthersWorkspace | Workspace) => string }

/** The examples, my workspaces and those that others share with me. An administrator can also search, and then finds all others too. */
function Spaces({ spaces, current, pick, size, examplesSize }: Choice & { spaces: Workspace[]; examplesSize: (w: Workspace) => string }) {
  const admin = useMe().data?.user.role === 'admin'
  const [search, setSearch] = useState('')
  const text = search.trim()
  const found = spaces.filter((w) => hasWords(`${w.name} ${w.owner}`, text))
  const examples = examplesOf(found)
  const own = found.filter((w) => w.mine), shared = found.filter((w) => !w.mine && !w.as_admin && !w.examples)
  const row = (w: Workspace) => (
    <Row key={w.id} name={w.name} on={w === current} isNew={w.is_new && w !== current} pick={() => pick(w.id)}
      about={!w.mine ? `${w.owner}${w.role === 'owner' ? '' : w.role === 'edit' ? ', can edit' : ', view only'}` : w.members ? `Shared with ${w.members}` : ''} size={size(w)} />
  )
  return (
    <>
      {admin && <label className="search"><Icon name="search" /><input type="search" autoFocus aria-label="Search workspaces" placeholder="Search all workspaces, by name or owner" value={search} onChange={(e) => setSearch(e.target.value)} /></label>}
      {examples && <ul className="pinned"><Row name={examples.name} pinned on={examples === current} pick={() => pick(examples.id)} about="For everyone, view only" size={examplesSize(examples)} /></ul>}
      {own.length > 0 && <><h3>My workspaces</h3><ul>{own.map(row)}</ul></>}
      {shared.length > 0 && <><h3>Shared with me</h3><ul>{shared.map(row)}</ul></>}
      {admin && <Others text={text} current={current} pick={pick} size={size} />}
    </>
  )
}

/** Only administrators can open what is not shared with them. There can be thousands, so the server searches. */
function Others({ text, current, pick, size }: Choice & { text: string }) {
  const { data, error } = useQuery({ queryKey: ['others-workspaces', text], queryFn: () => api.othersWorkspaces(text), placeholderData: keepPreviousData, staleTime: 0 })
  const open = current !== EVERYONE && current.as_admin ? current : null
  const found: (OthersWorkspace | Workspace)[] = data?.workspaces ?? []
  const rows = open && !text && !found.some((w) => w.id === open.id) ? [open, ...found] : found // the open one is always there
  return (
    <section className="others" aria-label="Workspaces of others">
      <h3>Workspaces of others <span className="muted">You can open them as an administrator</span></h3>
      {error ? <p className="error-text" role="alert">{error.message}</p> : !data ? <Spinner label="Loading" /> : (
        <>
          <ul>{rows.map((w) => <Row key={w.id} name={w.name} on={w.id === open?.id} pick={() => pick(w.id)} about={w.owner} size={size(w)} />)}</ul>
          {!rows.length && <p className="muted small">{text ? `Nothing matches “${text}”.` : 'Nobody else has recordings or databases yet.'}</p>}
          {data.more && <p className="muted small">There are more. Type {text ? 'more of the name' : 'a name at the top'} to find them.</p>}
        </>
      )}
    </section>
  )
}

/** So that nobody takes the work of others for the own one. */
export function AsAdmin({ space, mine, children }: { space: Workspace; mine: string; children: string }) {
  if (!space.as_admin) return null
  return (
    <div className="open-folder">
      <button type="button" onClick={() => { location.hash = mine }}><Icon name="back" /> {children}</button>
      <span className="muted">You see this workspace as an administrator. It belongs to <b>{space.owner}</b>, and is not shared with you. You can change everything in it, so be careful.</span>
    </div>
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
