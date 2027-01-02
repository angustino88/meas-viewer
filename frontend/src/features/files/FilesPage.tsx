import { useMutation, useQuery } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { BulkAction, Folder, Measurement, StorageUsage, Workspace } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { downloadFrom } from '../../shared/download'
import { formatBytes, formatCount, formatSeconds, formatStart } from '../../shared/format'
import { useTitle } from '../../shared/title'
import { FormatBadge, Icon, IconButton, Notice, ThemeButton } from '../../shared/ui'
import { isVideo } from '../../shared/videos'
import { openAnswer } from '../assistant/assistant'
import { AskBackCard } from '../assistant/Collect'
import { CheckCell } from '../checks/CheckCell'
import { ChecksDialog } from '../checks/ChecksDialog'
import type { CodeView } from '../code/code'
import { CodeDialog, ImportState } from '../code/CodeDialog'
import { FeedbackButton } from '../feedback/FeedbackButton'
import { Guide } from '../guide/Guide'
import { liveAddress } from '../live/state'
import { useMe } from '../login/Login'
import { UserMenu } from '../account/UserMenu'
import { openTeamWindow, teamAddress, useMay, useMyTeam, useNewTeams } from '../teams/state'
import { TeamNotice } from '../teams/TeamWindow'
import { AccessRequests, NoAccess, useLinkedSpace } from '../spaces/Access'
import { Brand } from '../spaces/Brand'
import { SpaceDialog } from '../spaces/SpaceDialog'
import { AsAdmin, SpaceMenu } from '../spaces/SpaceMenu'
import { canEdit, choose as chooseSpace, currentOf, EVERYONE, examplesOf, inSpace, linkTo, openTo, type Place, placeAddress, titleOfSpace, useChosen, useSpaces } from '../spaces/spaces'
import { closeDeleted, nameFile, openFile } from '../workspace/openFiles'
import { useLayout } from '../workspace/shortcuts'
import { nameOnly, origin } from './archive'
import { type Chosen, droppedWithCode, sorted } from './dropped'
import { DropPlace, ExamplesCard, FolderDialog, FolderIcon, Folders, FolderTag } from './Folders'
import { drag, listed, useFolders } from './folders'
import { FilterBar, sortBy, useFileList } from './FilterBar'
import { filterFiles, isFiltered, NO_FILTER, noFile } from './filter'
import { MoveSelect, type Target } from './MoveSelect'
import { toggle } from './select'
import { SelectionBar } from './SelectionBar'
import { partners } from '../workspace/compare'
import { openInOneWindow } from '../workspace/session'
import { type Sorting, sortFiles } from './sort'
import { offerUndo, recordings, refreshFiles, restore, TrashDialog, UndoBar } from './Trash'
import { UploadList, useMeasurements } from './UploadList'
import { ACCEPT, addFiles, useUploads } from './uploads'

/** `at`: the workspace and the folder of the address. Without it, those that were chosen last. */
export function FilesPage({ at }: { at: Place | null }) {
  const uploads = useUploads((s) => s.uploads)
  const [over, setOver] = useState(false)
  const [problems, setProblems] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)
  const choose = () => input.current?.click()

  const files = useMeasurements()
  const usage = useQuery({ queryKey: ['usage'], queryFn: api.usage, refetchInterval: 15_000 })
  const spaces = useSpaces()
  const admin = useMe().data?.user.role === 'admin'
  const asking = useNewTeams(admin).data?.length ?? 0
  const team = useMyTeam().data?.team
  const chosen = useChosen((s) => s.id)
  // The link of somebody else can be for a workspace that is not in the list, or for one that this person cannot open.
  const foreign = at && at.space !== EVERYONE && spaces.data && !spaces.data.some((w) => w.id === at.space) ? at.space : null
  const linked = useLinkedSpace(foreign)
  const current = spaces.data && !foreign ? currentOf(spaces.data, at?.space ?? chosen) : undefined
  const currentId = current === EVERYONE ? EVERYONE : current?.id
  // So that the address can be copied, and "back" from a recording comes to the same folder.
  useEffect(() => {
    if (!currentId) return
    if (at) chooseSpace(currentId, at.folder)
    else location.replace(placeAddress(currentId, currentId === useChosen.getState().id ? useChosen.getState().folder : null))
  }, [currentId, at?.space, at?.folder])
  const space = current && current !== EVERYONE ? current : null
  const editable = !!space && canEdit(space)
  const examples = examplesOf(spaces.data ?? [])
  const isNew = space?.is_new ? space.id : null
  useEffect(() => { if (isNew) void api.seenWorkspace(isNew).then(refreshFiles) }, [isNew])
  const folders = useFolders(space?.id)
  const folder = at?.folder ? folders.data?.find((f) => f.id === at.folder) ?? null : null
  useTitle(folder?.name, titleOfSpace(current))
  const go = (to: Folder | null) => { location.hash = placeAddress(space!.id, to?.id) }
  const [tag, setTag] = useState<string | null>(null)
  /** What gets a new folder: nothing, or recordings that go into it. */
  const [making, setMaking] = useState<{ of: Folder | 'new'; ids: string[] } | null>(null)
  const targets = spaces.data?.filter((w) => canEdit(w) && w !== space) ?? []
  const [settings, setSettings] = useState(false)
  const [dialog, setDialog] = useState<'checks' | 'trash' | null>(null)
  useEffect(() => useUploads.setState({ open: false }), []) // this page always shows the list

  /** The window with the source code. Something new that is dropped opens it anew. */
  const [code, setCode] = useState<{ view: CodeView; key: number; open: boolean }>({ view: { show: 'list' }, key: 0, open: false })
  const showCode = (view: CodeView) => setCode((now) => ({ view, key: now.key + 1, open: true }))
  async function start(list: Promise<Chosen>) {
    if (!space) return
    if (!editable) return setProblems([`you can only view “${space.name}”`])
    const { files, code } = await list
    if (code.length) showCode({ show: 'add', files: code })
    setProblems(await addFiles(files, space.id, folder?.id ?? null))
  }

  // Uploads of this tab have their own row until the server is done with them.
  const own = new Set(uploads.map((u) => u.id))
  const rows = current && files.data?.filter((m) => inSpace(m, current, spaces.data!) && !(own.has(m.id) && m.status !== 'READY' && m.status !== 'FAILED' && m.status !== 'WAITING'))

  const [search, setSearch] = useState('')
  const { filter, sorting, space: filterOf } = useFileList()
  const filtered = isFiltered(filter), fitting = rows && filterFiles(rows, filter)
  useEffect(() => { if (currentId && currentId !== filterOf) useFileList.setState({ filter: NO_FILTER, space: currentId }) }, [currentId, filterOf])
  const shown = rows && !(space && folders.isPending) ? listed(folders.data ?? [], fitting!, { open: folder, tag, search, filtered }) : undefined
  const found = shown && sortFiles(shown.files, sorting)

  const together = useMemo(() => partners(files.data ?? []), [files.data])
  const [chosenIds, setChosenIds] = useState<ReadonlySet<string>>(new Set())
  const last = useRef<string | null>(null)
  useEffect(() => { setChosenIds(new Set()); last.current = null }, [space?.id, folder?.id])
  useEffect(() => setTag(null), [space?.id])
  const choosable = found?.filter(canChoose) ?? []
  const selected = choosable.filter((m) => chosenIds.has(m.id)) // not those that the search hides
  const select = (id: string, on: boolean, shift: boolean) => { setChosenIds((now) => toggle(now, choosable.map((m) => m.id), id, on, last.current, shift)); last.current = id }
  const [refused, setRefused] = useState<string | null>(null)
  const bulk = useMutation({
    mutationFn: async ({ action, to, ids }: { action: BulkAction; to?: Target; ids?: string[] }) => {
      setRefused(null)
      const chosen = ids ? rows!.filter((m) => ids.includes(m.id)) : selected
      // Only a recording that is ready can be moved, kept or restored.
      const files = action === 'delete' || action === 'folder' ? chosen : chosen.filter((m) => m.status === 'READY')
      const { done, problems } = await api.bulk(files.map((m) => m.id), action, to)
      if (problems.length) setRefused(problems.map((x) => `${x.filename ?? 'a deleted file'}: ${x.detail}`).join(' '))
      if (action === 'delete') { offerRestore(files.filter((m) => done.includes(m.id))); closeDeleted(...done) }
      if (action === 'delete' || action === 'move' || action === 'folder') setChosenIds(new Set())
    },
    onSettled: refreshFiles,
  })
  const put = (ids: string[], to: Folder | null) => { if (ids.length) bulk.mutate({ action: 'folder', to: { folder_id: to?.id ?? '' }, ids }) }
  function act(action: BulkAction, to?: Target) {
    const lost = selected.filter((m) => m.status !== 'READY').length
    if (action === 'delete' && lost && !confirm(`${lost} of these files ${lost === 1 ? 'is' : 'are'} not ready, and cannot be restored after deleting. Delete all ${selected.length}?`)) return
    bulk.mutate({ action, to })
  }

  const shownTo = !space || space.mine ? 'Only for me' : space.as_admin ? `Workspace of ${space.owner}` : space.team_id === team?.id ? openTo({ ...space, members: 0 }) : `Shared by ${space.owner}`
  // In the workspace of another team, the storage of that team counts.
  const limit = formatBytes(Math.min(usage.data?.max_upload_bytes ?? 10e9, storageOf(usage.data, space)?.total ?? Infinity))
  const days = usage.data?.expire_days ?? 14
  const nothing = !!folders.data && found?.length === 0 && !shown?.folders.length && !search && !tag && !filtered && !uploads.some((u) => u.workspace === space?.id)
  const head = (by: Sorting['by'], label: string, right = false, before: ReactNode = null) => <SortHead by={by} right={right} sorting={sorting} set={sortBy} before={before}>{label}</SortHead>

  if (linked.missing) return <NoAccess what="this workspace" of={{ workspace_id: foreign! }} />
  return (
    <div className={`files ${over ? 'over' : ''}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(editable) } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={(e) => { e.preventDefault(); setOver(false); void start(droppedWithCode(e.dataTransfer)) }}>
      <header className="appbar">
        <Brand />
        <span className="spacer" />
        {admin && <button type="button" title="The report about all workspaces, teams and people" onClick={() => { location.hash = '#/admin' }}><Icon name="chart" /> Administration{asking > 0 && <span className="news-count" title={`${asking} pending ${asking === 1 ? 'request' : 'requests'} for a new team`}>{asking}<span className="sr-only"> pending</span></span>}</button>}
        {team && <a className="button" href={teamAddress(team.id)} title="Members, storage and settings of your team"><Icon name="share" /> {team.name}{team.waiting > 0 && <span className="news-count" title={`${team.waiting} pending ${team.waiting === 1 ? 'request' : 'requests'} to join`}>{team.waiting}<span className="sr-only"> pending</span></span>}</a>}
        <button type="button" onClick={() => useLayout.setState({ guide: 'start' })}><Icon name="guide" /> Guide</button>
        <a className="button" href="#/manual" target="_blank" title="Step-by-step instructions, in a new tab"><Icon name="book" /> Manual</a>
        <FeedbackButton />
        <ThemeButton />
        <UserMenu />
      </header>

      <main>
        <div className="files-head">
          {spaces.data && current ? <SpaceMenu spaces={spaces.data} current={current} openTrash={() => setDialog('trash')} shared={files.data?.filter((m) => inSpace(m, EVERYONE, spaces.data!)).length ?? 0} /> : <h2>Recordings</h2>}
          {space && space !== examples && <button type="button" title={`Access, knowledge and access keys. Current access: ${shownTo}`} onClick={() => setSettings(true)}><Icon name="share" /> Share <span className="muted share-state">{shownTo}</span></button>}
          {space && <button type="button" title="What is checked in every new recording" onClick={() => setDialog('checks')}><Icon name="checks" /> Checks</button>}
          {space && <button type="button" title="Open and compare DBC, ARXML, KCD and SYM files" onClick={() => { location.hash = '#/databases' }}><Icon name="table" /> Databases</button>}
          {space && (editable || space === examples) && <button type="button" title="The software of the control units. The assistant uses it to determine causes" onClick={() => showCode({ show: 'last' })}><Icon name="code" /> Source code</button>}
          <label className="search">
            <Icon name="search" />
            <input type="search" placeholder={folders.data?.length ? 'Search all files' : 'Search files'} aria-label="Search files" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <span className="spacer" />
          {usage.data && <Capacity usage={usage.data} space={space} />}
          {editable && !folder && <button type="button" title="Folders have a color and tags, and are visible to everyone in this workspace" onClick={() => setMaking({ of: 'new', ids: [] })}><Icon name="folder" /> New folder</button>}
          <button type="button" className="primary" disabled={!editable} title={editable ? undefined : 'You can only view these recordings'} onClick={choose}><Icon name="upload" /> Upload</button>
          <input ref={input} type="file" multiple hidden accept={ACCEPT}
            onChange={(e) => { void start(sorted([...(e.target.files ?? [])])); e.target.value = '' }} />
        </div>

        <TeamNotice />
        <AccessRequests />
        <AskBackCard />
        {space && space === examples && (
          <div className="open-folder">
            <button type="button" onClick={() => { location.hash = placeAddress(spaces.data![0]!.id) }}><Icon name="back" /> My recordings</button>
            <span className="muted">Simulated drives with matching software, for evaluation. They are available to everyone and cannot be changed or deleted. To edit a recording, download it and upload it to your workspace.</span>
          </div>
        )}
        {space && <AsAdmin space={space} mine={placeAddress(spaces.data![0]!.id)}>My recordings</AsAdmin>}
        {folder && (
          <DropPlace className="open-folder" put={editable ? (ids) => put(ids, null) : null}>
            <button type="button" title="Back to all folders. Drop recordings here to take them out of this one" onClick={() => go(null)}><Icon name="back" /> All folders</button>
            <FolderIcon of={folder} size={24} /><h3 className="name" title={folder.name}>{folder.name}</h3>
            {folder.tags.map((x) => <span key={x} className="tag">{x}</span>)}
            {editable && <IconButton icon="edit" label="Change this folder" onClick={() => setMaking({ of: folder, ids: [] })} />}
            <CopyLink hash={placeAddress(space!.id, folder.id)} />
          </DropPlace>
        )}
        {problems.length > 0 && <Notice tone="warning">Not uploaded: {problems.join('; ')}.</Notice>}
        {usage.data?.warning && (
          <Notice tone={usage.data.blocked ? 'error' : 'warning'}>
            {usage.data.blocked
              ? 'The disk is almost full, so new uploads are blocked. Delete files you no longer need.'
              : 'The disk is filling up. Please delete files you no longer need.'}
          </Notice>
        )}
        {files.error && <Notice tone="error">{files.error.message}</Notice>}
        {spaces.error && <Notice tone="error">{spaces.error.message}</Notice>}

        {refused && <Notice tone="warning">Not possible for {refused} <button type="button" className="link" onClick={() => setRefused(null)}>Close</button></Notice>}
        {bulk.error && <Notice tone="error">{bulk.error.message}</Notice>}

        <UploadList />
        {space && <ImportState space={space.id} />}
        {space && rows && shown && <Folders pinned={examples && space !== examples && !folder && !search && !tag && !filtered && <ExamplesCard space={examples} open={() => { location.hash = placeAddress(examples.id) }} />} folders={shown.folders} all={folder && !search ? [] : folders.data ?? []} files={fitting!} tag={tag} setTag={setTag} open={go} edit={editable ? (f) => setMaking({ of: f, ids: [] }) : null} put={put} />}
        {rows && found && (rows.length > 1 || filtered) && <FilterBar files={folder && !search ? rows.filter((m) => m.folder_id === folder.id) : rows} found={found.length} filter={filter} setFilter={(to) => useFileList.setState({ filter: to })} sorting={sorting} setSorting={sortBy} />}
        {selected.length > 0 && <SelectionBar files={selected} folders={folders.data?.filter((f) => f.id !== folder?.id) ?? []} targets={targets} busy={bulk.isPending} act={act} newFolder={() => setMaking({ of: 'new', ids: selected.map((m) => m.id) })} clear={() => setChosenIds(new Set())} />}

        {nothing && !editable ? <p className="empty">There are no recordings here.</p> : nothing ? (
          <button type="button" className="first-file" onClick={choose}>
            <Icon name="upload" size={28} />
            <strong>{folder ? 'This folder is empty. Drop a recording here, or click to choose one' : 'Drop a recording here, or click to choose one'}</strong>
            <span>MF4, MDF, BLF, ASC or ByteSoup (BS), up to {limit}, also in ZIP files and whole folders. A video with the same name as a recording is assigned to it. DBC, ARXML, KCD and SYM files are added to the library of this workspace. The folder or ZIP file with the software of a control unit is imported as source code.</span>
          </button>
        ) : found && !(found.length === 0 && shown!.folders.length > 0) && (
          <table className="file-table">
            <thead>
              <tr>{head('name', 'File', false, choosable.length > 0 && <SelectAll some={selected.length > 0} all={selected.length === choosable.length} set={(on) => setChosenIds(new Set(on ? choosable.map((m) => m.id) : []))} />)}{current === EVERYONE && <th>Owner</th>}{head('recorded', 'Recorded')}{head('created', 'Uploaded')}{head('length', 'Length', true)}{head('size', 'Size', true)}<th>Status</th><th>Deleted on</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {found.map((m) => {
                const home = folders.data?.find((f) => f.id === m.folder_id)
                return <FileRow key={m.id} m={m} partner={together.get(m.id)} space={space} folders={folders.data?.filter((f) => f !== home) ?? []} home={home} open={home && home !== folder ? () => { setSearch(''); setTag(null); go(home) } : null} targets={targets} choose={choose} chosen={chosenIds.has(m.id)} select={select}
                  dragged={editable ? () => (chosenIds.has(m.id) ? selected.map((x) => x.id) : [m.id]) : null} newFolder={() => setMaking({ of: 'new', ids: [m.id] })} />
              })}
              {found.length === 0 && (search || filtered) && <tr><td colSpan={9} className="empty">{noFile(search, filtered)}</td></tr>}
            </tbody>
          </table>
        )}
        {space !== examples && <p className="muted hint">
          Drop files or folders anywhere on this page to upload them, including folders with source code. ZIP files upload faster and can contain several recordings. Recordings are deleted {days} days after they were last opened, so keep your original files. Deleted recordings can be restored for {usage.data?.trash_days ?? 7} days.
        </p>}
      </main>
      <Guide />
      {space && <FolderDialog of={making?.of ?? null} workspace={space.id} all={folders.data ?? []} onClose={() => setMaking(null)}
        done={(f) => { if (f && making?.ids.length) put(making.ids, f); if (!f && folder) go(null) }} />}
      {space && <SpaceDialog space={space} open={settings} onClose={() => setSettings(false)} />}
      {space && <CodeDialog key={`${space.id}-${code.key}`} space={space} edit={editable} open={code.open} start={code.view} onClose={() => setCode((now) => ({ ...now, open: false }))} />}
      {space && <ChecksDialog space={space} open={dialog === 'checks'} onClose={() => setDialog(null)} />}
      <TrashDialog open={dialog === 'trash'} onClose={() => setDialog(null)} />
      <UndoBar />
      {over && <div className="drop-hint"><Icon name="upload" size={28} /> Drop to upload</div>}
    </div>
  )
}

/** What can only be viewed can still be opened together with others. */
const canChoose = (m: Measurement) => m.mine || m.status === 'READY'

/** For others in the workspace. */
function CopyLink({ hash }: { hash: string }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => { if (copied) { const timer = setTimeout(() => setCopied(false), 2500); return () => clearTimeout(timer) } }, [copied])
  const copy = async () => { if (await copyText(linkTo(hash))) setCopied(true); else prompt('Copy this link:', linkTo(hash)) }
  return <><IconButton icon="copy" label="Copy a link to this folder" onClick={() => void copy()} />{copied && <span className="muted" role="status">Link copied</span>}</>
}

const working = ({ by, step, paused, asks }: Measurement['working'][number]) => asks ? `AI Assistant: question for ${by}` : `AI Assistant: ${paused ? 'paused' : `step ${step}`}, ${by}`
const unconfirmed = (n: number) => `${formatCount(n)} answer${n === 1 ? '' : 's'} not confirmed`

function offerRestore(files: Measurement[]) {
  const ready = files.filter((m) => m.status === 'READY')
  const open = ready.reduce((n, m) => n + m.unconfirmed, 0) // it is easier to say what it was while the recording is there
  // Not before the list is without them
  if (ready.length) void refreshFiles().then(() => offerUndo(`${ready.length === 1 ? `“${ready[0]!.filename}” was deleted` : `${recordings(ready.length)} were deleted`}${open ? `, with ${unconfirmed(open)}` : ''}.`, () => restore(ready.map((m) => m.id))))
}

async function rename(m: Measurement, name: string) {
  const { filename } = await api.change(m.id, { name })
  nameFile(m.id, filename)
  queryClient.setQueryData<Measurement>(['measurement', m.id], (open) => open && { ...open, filename })
  await refreshFiles()
  return filename
}

/** In place of the name. The extension stays, because it says what is in the file. */
function Rename({ m, done }: { m: Measurement; done: () => void }) {
  const [name, setName] = useState(nameOnly(m.filename))
  const save = useMutation({
    mutationFn: () => rename(m, name),
    onSuccess: (now) => { done(); if (now !== m.filename) offerUndo(`“${m.filename}” is now “${now}”.`, () => rename(m, nameOnly(m.filename))) },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (name.trim() && !save.isPending) save.mutate() }
  return (
    <form className="rename" onSubmit={submit} onKeyDown={(e) => { if (e.key === 'Escape') done() }}>
      <input autoFocus aria-label={`New name of ${m.filename}`} maxLength={250} value={name} onFocus={(e) => e.target.select()} onChange={(e) => setName(e.target.value)} />
      <span className="muted">{m.filename.slice(nameOnly(m.filename).length)}</span>
      <button type="submit" className="primary" disabled={!name.trim() || save.isPending}>Rename</button>
      <button type="button" onClick={done}>Cancel</button>
      {save.error && <span className="error-text small">{save.error.message}</span>}
    </form>
  )
}

function SelectAll({ some, all, set }: { some: boolean; all: boolean; set: (on: boolean) => void }) {
  const box = useRef<HTMLInputElement>(null)
  useEffect(() => { box.current!.indeterminate = some && !all }, [some, all])
  return <input ref={box} type="checkbox" aria-label="Select all files" checked={all} onChange={(e) => set(e.target.checked)} />
}

function SortHead({ by, right, sorting, set, before, children }: { by: Sorting['by']; right: boolean; sorting: Sorting; set: (s: Sorting) => void; before: ReactNode; children: ReactNode }) {
  const on = sorting.by === by
  return (
    <th className={right ? 'right' : ''} aria-sort={on ? (sorting.down ? 'descending' : 'ascending') : undefined}>
      {before}
      <button type="button" className="sort" onClick={() => set({ by, down: on ? !sorting.down : by !== 'name' })}>
        {children}{on && <Icon name={sorting.down ? 'down' : 'up'} size={12} />}
      </button>
    </th>
  )
}

/** What an upload counts for: the team, or the person for My workspace. That of another team is not known here. */
const storageOf = (usage: StorageUsage | undefined, space: Workspace | null) =>
  space?.mine && usage ? { name: 'My workspace', about: 'Only My workspace', used: usage.own_bytes, total: usage.quota_bytes }
    : space?.team_id && space.team_id === usage?.team?.id ? { name: 'Team', about: `All workspaces of ${usage.team.name} together`, used: usage.team.used, total: usage.team.quota } : null

function Capacity({ usage, space }: { usage: StorageUsage; space: Workspace | null }) {
  const counted = storageOf(usage, space)
  if (!counted) return null
  const { used, total } = counted
  const tone = usage.blocked ? 'critical' : usage.warning ? 'warning' : ''
  return (
    <div className="capacity" title={`${counted.about}\nServer disk: ${formatBytes(usage.free_bytes)} free of ${formatBytes(usage.total_bytes)}`}>
      <span>{counted.name} <b>{formatBytes(used)}</b> of {formatBytes(total)}</span>
      <span className={`meter ${tone}`}><i style={{ width: `${Math.min(100, (used / total) * 100)}%` }} /></span>
    </div>
  )
}

/** `space` is null for a recording that is shared with everyone, without its workspace. */
interface RowProps {
  m: Measurement
  partner: Measurement | undefined // the bus log or measurement file with the same name
  space: Workspace | null
  home: Folder | undefined // that it is in
  open: (() => void) | null // this folder, when it is not the open one
  folders: Folder[] // the other ones
  targets: Workspace[]
  chosen: boolean
  choose: () => void
  select: (id: string, on: boolean, shift: boolean) => void
  dragged: (() => string[]) | null // what goes along when this row is dragged
  newFolder: () => void
}
function FileRow({ m, partner, space, home, open: openHome, folders, targets, choose, chosen, select, dragged, newFolder }: RowProps) {
  const [confirming, setConfirming] = useState(false)
  const [moving, setMoving] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const act = useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: refreshFiles })
  const save = useMutation({ mutationFn: () => api.original(m.id), onSuccess: (address) => downloadFrom(address, m.filename) })
  const moveTo = (to: Target) => act.mutate(() => api.change(m.id, to), { onSettled: () => setMoving(false) })
  const canLog = m.format === 'blf' || m.format === 'asc'
  const sharing = useMay('share'), keeping = useMay('keep')
  return (
    <tr className={`${m.status === 'READY' ? 'ready' : ''} ${chosen ? 'chosen' : ''}`} draggable={!!dragged && !renaming} onDragStart={(e) => { if (dragged) drag(e.dataTransfer, dragged()) }}>
      <td>
        <div className="file-name">
          {canChoose(m) && <input type="checkbox" aria-label={`Select ${m.filename}`} checked={chosen} onChange={(e) => select(m.id, e.target.checked, (e.nativeEvent as MouseEvent).shiftKey)} />}
          <FormatBadge format={m.format} />
          <div>
          {renaming ? <Rename m={m} done={() => setRenaming(false)} /> : m.status === 'READY'
            ? <a className="link" href={`#/m/${m.id}`} draggable={false} title="Open it in a tab. With Ctrl, in a new tab of the browser" onClick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); openFile(m) }}>{m.filename}</a>
            : <span>{m.filename}</span>}
          {m.changed && <span className="tag" title={`This is not an original recording. It was created from ${m.changed.source_name} with ${m.changed.count} change${m.changed.count === 1 ? '' : 's'}`}><Icon name="edit" size={13} /> Changed</span>}
          {m.video && <span className="tag" title={`${m.video.filename}. It is in the Video tab of the recording`}><Icon name="video" size={13} /> Video</span>}
          {partner && <button type="button" className="tag partner" title={`Open it together with ${partner.filename}, in one window with one time axis`} onClick={() => openInOneWindow([m, partner])}><Icon name="compare" size={13} /> Open with {partner.filename}</button>}
          {home && openHome && <FolderTag of={home} open={openHome} />}
          {space && m.shared && <span className="tag shared">Shared with everyone</span>}
          {m.live.length > 0 && <a className="tag live" href={liveAddress(m.id)} title={`${m.live.join(', ')} ${m.live.length === 1 ? 'works' : 'work'} on this recording now. Click to work together`}><Icon name="live" size={13} /> Collaborating: {m.live.length > 2 ? `${m.live.length} people` : m.live.join(', ')}</a>}
          {(m.frame_count !== null || m.archive_path) && (
            <div className="muted small">
              {[m.frame_count !== null && `${formatCount(m.frame_count)} frames`, m.archive_path && `from ${origin(m)}`].filter(Boolean).join(', ')}
            </div>
          )}
          </div>
        </div>
      </td>
      {!space && <td>{m.owner}</td>}
      <td className="muted">{m.start_time_ns ? formatStart(m.start_time_ns, !canLog) : '–'}</td>
      <td className="muted">{new Date(m.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}{space && !space.mine && m.uploaded_by && <div className="small" title="Uploaded by">{m.uploaded_by}</div>}</td>
      <td className="right" title={m.status === 'READY' && m.duration_ns === null ? 'Available after the first signal is read' : undefined}>{m.duration_ns !== null ? `${formatSeconds(m.duration_ns, 1)} s` : '–'}</td>
      <td className="right">{formatBytes(m.size_bytes)}</td>
      <td><StatusCell m={m} refresh={refreshFiles} /></td>
      <td>{m.keep ? 'Kept' : m.expires_at ? new Date(m.expires_at).toLocaleDateString('en-GB', { dateStyle: 'medium' }) : '–'}</td>
      <td className="actions">
        {!confirming && !moving && (m.status === 'READY' || m.status === 'FAILED' || m.status === 'WAITING') &&
          <IconButton icon="download" label={`Download ${m.filename}`} disabled={save.isPending} onClick={() => save.mutate()} />}
        {!m.mine ? null : confirming ? (
          <>
            <button type="button" className="danger" onClick={() => act.mutate(() => api.remove(m.id))}>Delete file</button>
            <button type="button" onClick={() => setConfirming(false)}>Cancel</button>
          </>
        ) : moving ? (
          <>
            <MoveSelect label={`Move ${m.filename} to`} folders={folders} inFolder={!!home} spaces={m.status === 'READY' ? targets : []} disabled={act.isPending} autoFocus move={moveTo} newFolder={() => { setMoving(false); newFolder() }} />
            <button type="button" onClick={() => setMoving(false)}>Cancel</button>
          </>
        ) : (
          <>
            {m.status === 'UPLOADING' &&
              <button type="button" onClick={choose} title="Choose the same file again. What has already arrived is not sent twice.">Continue</button>}
            {(m.status === 'QUEUED' || m.status === 'INDEXING') &&
              <button type="button" onClick={() => act.mutate(() => api.cancel(m.id))}>Stop</button>}
            {(m.status === 'FAILED' || m.status === 'CANCELED') &&
              <IconButton icon="retry" label="Process again" onClick={() => act.mutate(() => api.retry(m.id))} />}
            {m.status === 'READY' && !renaming && <IconButton icon="edit" label={`Rename ${m.filename}`} onClick={() => setRenaming(true)} />}
            {m.status === 'READY' &&
              <IconButton icon="move" label="Move to a folder or another workspace" onClick={() => setMoving(true)} />}
            {space?.role === 'owner' && m.status === 'READY' &&
              <IconButton icon="share" className={m.shared ? 'on' : ''} aria-pressed={m.shared}
                label={m.shared ? 'Stop sharing' : `Share with everyone who can sign in (view only)${sharing ? '' : '. Requires a team'}`}
                onClick={() => !m.shared && !sharing ? openTeamWindow('share') : act.mutate(() => api.change(m.id, { shared: !m.shared }))} />}
            {m.status === 'READY' &&
              <IconButton icon="pin" className={m.keep ? 'on' : ''} aria-pressed={m.keep}
                label={m.keep ? 'Allow automatic deletion' : `Keep this file${keeping ? '' : '. Requires a team'}`}
                onClick={() => !m.keep && !keeping ? openTeamWindow('keep') : act.mutate(() => api.change(m.id, { keep: !m.keep }))} />}
            <IconButton icon="trash" label={`Delete ${m.filename}`} disabled={act.isPending}
              onClick={() => (m.status === 'READY' ? act.mutate(() => api.remove(m.id).then(() => { closeDeleted(m.id); offerRestore([m]) })) : setConfirming(true))} />
          </>
        )}
        {(act.error ?? save.error) && <div className="error-text small">{(act.error ?? save.error)!.message}</div>}
      </td>
    </tr>
  )
}

function StatusCell({ m, refresh }: { m: Measurement; refresh: () => void }) {
  const notes = m.warnings.length
  switch (m.status) {
    case 'READY':
      return (
        <>
          {notes > 0 ? <span className="status notes" title={m.warnings.join('\n')}><Icon name="warning" size={14} /> Ready, {notes} note{notes > 1 ? 's' : ''}</span> : <span className="status good"><Icon name="check" size={14} /> Ready</span>}
          {m.checks && <CheckCell m={m} result={m.checks} refresh={refresh} />}
          {m.working.map((x) => <button key={x.id} type="button" className="check-result" title={`Question from ${x.by}: ${x.question}\n${x.asks ? `The assistant is waiting for a reply from ${x.by}.` : x.paused ? `It continues when ${x.by} opens the recording.` : `After ${x.most_steps} steps at most, the assistant writes the answer.`} Click to open it`} onClick={() => openAnswer(m.id, x.id, '')}>{working(x)}</button>)}
          {m.unconfirmed > 0 && <button type="button" className="check-result" title="The assistant has proposed causes. The actual cause has not been confirmed yet. Click to open the answers" onClick={() => openAnswer(m.id, null, '')}>{unconfirmed(m.unconfirmed)}</button>}
        </>
      )
    case 'INDEXING':
      return (
        <span className="status">{m.format === 'zip' ? 'Unpacking' : isVideo(m.format) ? 'Converting' : 'Reading'}
          <span className="meter second"><i style={{ width: `${m.progress * 100}%` }} /></span>
          <span className="percent">{Math.floor(m.progress * 100)}%</span>
        </span>
      )
    case 'WAITING': return <span className="muted" title="It is assigned automatically to a recording with this name. Alternatively, open a recording and select it in the Video tab">Waiting for the recording {nameOnly(m.filename)}</span>
    case 'QUEUED': return <span>Waiting</span>
    case 'UPLOADING': return <span className="muted">{Math.floor(m.progress * 100)}% uploaded</span>
    case 'CANCELED': return <span className="muted">Stopped</span>
    case 'FAILED': return <span className="error-text">{m.error ?? 'Failed'}</span>
  }
}
