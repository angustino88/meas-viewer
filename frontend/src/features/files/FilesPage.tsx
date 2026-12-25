import { useMutation, useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { BulkAction, Measurement, StorageUsage, Workspace } from '../../api/types'
import { downloadFrom } from '../../shared/download'
import { formatBytes, formatCount, formatSeconds, formatStart } from '../../shared/format'
import { FormatBadge, Icon, IconButton, Notice, ThemeButton } from '../../shared/ui'
import { CheckCell } from '../checks/CheckCell'
import { ChecksDialog } from '../checks/ChecksDialog'
import { Guide } from '../guide/Guide'
import { liveAddress } from '../live/state'
import { useMe, UserMenu } from '../login/Login'
import { SpaceDialog } from '../spaces/SpaceDialog'
import { SpaceMenu } from '../spaces/SpaceMenu'
import { canEdit, currentOf, EVERYONE, inSpace, useChosen, useSpaces } from '../spaces/spaces'
import { useLayout } from '../workspace/shortcuts'
import { origin } from './archive'
import { droppedFiles } from './dropped'
import { toggle } from './select'
import { SelectionBar } from './SelectionBar'
import { type Sorting, sortFiles } from './sort'
import { offerUndo, recordings, refreshFiles, restore, TrashDialog, UndoBar } from './Trash'
import { UploadList, useMeasurements } from './UploadList'
import { ACCEPT, addFiles, useUploads } from './uploads'

export function FilesPage() {
  const uploads = useUploads((s) => s.uploads)
  const [over, setOver] = useState(false)
  const [problems, setProblems] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)
  const choose = () => input.current?.click()

  const files = useMeasurements()
  const usage = useQuery({ queryKey: ['usage'], queryFn: api.usage, refetchInterval: 15_000 })
  const spaces = useSpaces()
  const admin = useMe().data?.user.role === 'admin'
  const chosen = useChosen((s) => s.id)
  const current = spaces.data && currentOf(spaces.data, chosen)
  const space = current && current !== EVERYONE ? current : null
  const editable = !!space && canEdit(space)
  const targets = spaces.data?.filter((w) => canEdit(w) && w !== space) ?? []
  const [settings, setSettings] = useState(false)
  const [dialog, setDialog] = useState<'checks' | 'trash' | null>(null)
  useEffect(() => useUploads.setState({ open: false }), []) // this page always shows the list

  async function start(list: File[] | Promise<File[]>) {
    if (!space) return
    setProblems(editable ? await addFiles(await list, space.id) : [`you can only view “${space.name}”`])
  }

  // Uploads of this tab have their own row until the server is done with them.
  const own = new Set(uploads.map((u) => u.id))
  const rows = current && files.data?.filter((m) => inSpace(m, current, spaces.data!) && !(own.has(m.id) && m.status !== 'READY' && m.status !== 'FAILED'))

  const [search, setSearch] = useState('')
  const [sorting, setSorting] = useState<Sorting>({ by: 'created', down: true })
  const found = rows && sortFiles(rows.filter((m) => `${m.filename} ${m.archive_path ?? ''} ${m.owner ?? ''} ${m.uploaded_by ?? ''}`.toLowerCase().includes(search.trim().toLowerCase())), sorting)

  const [chosenIds, setChosenIds] = useState<ReadonlySet<string>>(new Set())
  const last = useRef<string | null>(null)
  useEffect(() => { setChosenIds(new Set()); last.current = null }, [space?.id])
  const choosable = found?.filter((m) => m.mine) ?? []
  const selected = choosable.filter((m) => chosenIds.has(m.id)) // not those that the search hides
  const select = (id: string, on: boolean, shift: boolean) => { setChosenIds((now) => toggle(now, choosable.map((m) => m.id), id, on, last.current, shift)); last.current = id }
  const [refused, setRefused] = useState<string | null>(null)
  const bulk = useMutation({
    mutationFn: async ({ action, to }: { action: BulkAction; to?: Workspace }) => {
      setRefused(null)
      // Only a recording that is ready can be moved, kept or restored.
      const files = action === 'delete' ? selected : selected.filter((m) => m.status === 'READY')
      const { done, problems } = await api.bulk(files.map((m) => m.id), action, to?.id)
      if (problems.length) setRefused(problems.map((x) => `${x.filename ?? 'a file that is gone'}: ${x.detail}`).join(' '))
      if (action === 'delete') offerRestore(files.filter((m) => done.includes(m.id)))
      if (action === 'delete' || action === 'move') setChosenIds(new Set())
    },
    onSettled: refreshFiles,
  })
  function act(action: BulkAction, to?: Workspace) {
    const lost = selected.filter((m) => m.status !== 'READY').length
    if (action === 'delete' && lost && !confirm(`${lost} of these files ${lost === 1 ? 'is' : 'are'} not ready, and cannot be restored after deleting. Delete all ${selected.length}?`)) return
    bulk.mutate({ action, to })
  }

  const limit = formatBytes(usage.data?.max_upload_bytes ?? 10e9)
  const days = usage.data?.expire_days ?? 14
  const nothing = rows?.length === 0 && !uploads.some((u) => u.workspace === space?.id)
  const head = (by: Sorting['by'], label: string, right = false, before: ReactNode = null) => <SortHead by={by} right={right} sorting={sorting} set={setSorting} before={before}>{label}</SortHead>

  return (
    <div className={`files ${over ? 'over' : ''}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(editable) } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={(e) => { e.preventDefault(); setOver(false); start(droppedFiles(e.dataTransfer)) }}>
      <header className="appbar">
        <Icon name="wave" size={20} />
        <h1>Meadas</h1>
        <span className="spacer" />
        {admin && <button type="button" title="The report about all workspaces and people, and their roles" onClick={() => { location.hash = '#/admin' }}><Icon name="chart" /> Administration</button>}
        <button type="button" onClick={() => useLayout.setState({ guide: 'start' })}><Icon name="guide" /> Guide</button>
        <a className="button" href="#/manual" target="_blank" title="Everything step by step, in a new tab"><Icon name="book" /> Manual</a>
        <ThemeButton />
        <UserMenu />
      </header>

      <main>
        <div className="files-head">
          {spaces.data && current ? <SpaceMenu spaces={spaces.data} current={current} openTrash={() => setDialog('trash')} shared={files.data?.filter((m) => inSpace(m, EVERYONE, spaces.data!)).length ?? 0} /> : <h2>Recordings</h2>}
          {space && <button type="button" onClick={() => setSettings(true)}><Icon name="share" /> {!space.mine ? (space.role === 'owner' ? `Workspace of ${space.owner}` : `Shared by ${space.owner}`) : space.members ? `Shared with ${space.members}` : 'Share'}</button>}
          {space && <button type="button" title="What is checked in every new recording" onClick={() => setDialog('checks')}><Icon name="checks" /> Checks</button>}
          {space && <button type="button" title="Open and compare DBC, ARXML, KCD and SYM files" onClick={() => { location.hash = '#/databases' }}><Icon name="table" /> Databases</button>}
          <label className="search">
            <Icon name="search" />
            <input type="search" placeholder="Search files" aria-label="Search files" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <span className="spacer" />
          {usage.data && <Capacity usage={usage.data} space={space} />}
          <button type="button" className="primary" disabled={!editable} title={editable ? undefined : 'You can only view these recordings'} onClick={choose}><Icon name="upload" /> Upload</button>
          <input ref={input} type="file" multiple hidden accept={ACCEPT}
            onChange={(e) => { start([...(e.target.files ?? [])]); e.target.value = '' }} />
        </div>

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
        {selected.length > 0 && <SelectionBar files={selected} targets={targets} busy={bulk.isPending} act={act} clear={() => setChosenIds(new Set())} />}

        {nothing && !editable ? <p className="empty">There are no recordings here.</p> : nothing ? (
          <button type="button" className="first-file" onClick={choose}>
            <Icon name="upload" size={28} />
            <strong>Drop a recording here, or click to choose one</strong>
            <span>MF4, MDF, BLF, ASC or ByteSoup (BS), up to {limit}, also in ZIP files and whole folders. DBC, ARXML, KCD and SYM files go to the library of this workspace.</span>
          </button>
        ) : found && (
          <table className="file-table">
            <thead>
              <tr>{head('name', 'File', false, choosable.length > 0 && <SelectAll some={selected.length > 0} all={selected.length === choosable.length} set={(on) => setChosenIds(new Set(on ? choosable.map((m) => m.id) : []))} />)}{current === EVERYONE && <th>Owner</th>}{head('recorded', 'Recorded')}{head('created', 'Uploaded')}{head('length', 'Length', true)}{head('size', 'Size', true)}<th>Status</th><th>Deleted on</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {found.map((m) => <FileRow key={m.id} m={m} space={space} targets={targets} choose={choose} chosen={chosenIds.has(m.id)} select={select} />)}
              {found.length === 0 && search && <tr><td colSpan={9} className="empty">No file matches “{search}”.</td></tr>}
            </tbody>
          </table>
        )}
        <p className="muted hint">
          Drop files or folders anywhere on this page to upload them. A ZIP uploads faster and can hold several recordings. You can work with other recordings meanwhile. They are deleted {days} days after they were last opened, so keep your originals. What you delete yourself can be restored for {usage.data?.trash_days ?? 7} days.
        </p>
      </main>
      <Guide />
      {space && <SpaceDialog space={space} open={settings} onClose={() => setSettings(false)} />}
      {space && <ChecksDialog space={space} open={dialog === 'checks'} onClose={() => setDialog(null)} />}
      <TrashDialog open={dialog === 'trash'} onClose={() => setDialog(null)} />
      <UndoBar />
      {over && <div className="drop-hint"><Icon name="upload" size={28} /> Drop to upload</div>}
    </div>
  )
}

function offerRestore(files: Measurement[]) {
  const ready = files.filter((m) => m.status === 'READY')
  // Not before the list is without them
  if (ready.length) void refreshFiles().then(() => offerUndo(ready.length === 1 ? `“${ready[0]!.filename}” was deleted.` : `${recordings(ready.length)} were deleted.`, () => restore(ready.map((m) => m.id))))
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

/** The limit of the user, for all own workspaces together. That of somebody else is not known here. */
function Capacity({ usage, space }: { usage: StorageUsage; space: Workspace | null }) {
  const { own_bytes: used, quota_bytes: total } = usage
  const tone = usage.blocked ? 'critical' : usage.warning ? 'warning' : ''
  return (
    <div className="capacity" title={`${space && !space.mine ? `Files in this workspace count for ${space.owner}, not for you.\n` : 'All your workspaces together\n'}Server disk: ${formatBytes(usage.free_bytes)} free of ${formatBytes(usage.total_bytes)}`}>
      <span>Your files <b>{formatBytes(used)}</b> of {formatBytes(total)}</span>
      <span className={`meter ${tone}`}><i style={{ width: `${Math.min(100, (used / total) * 100)}%` }} /></span>
    </div>
  )
}

/** `space` is null for a recording that is shared with everyone, without its workspace. */
function FileRow({ m, space, targets, choose, chosen, select }: { m: Measurement; space: Workspace | null; targets: Workspace[]; choose: () => void; chosen: boolean; select: (id: string, on: boolean, shift: boolean) => void }) {
  const [confirming, setConfirming] = useState(false)
  const [moving, setMoving] = useState(false)
  const act = useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: refreshFiles })
  const save = useMutation({ mutationFn: () => api.original(m.id), onSuccess: (address) => downloadFrom(address, m.filename) })
  const open = () => { location.hash = `#/m/${m.id}` }
  const moveTo = (workspace_id: string) => act.mutate(() => api.change(m.id, { workspace_id }), { onSettled: () => setMoving(false) })
  const canLog = m.format === 'blf' || m.format === 'asc'
  return (
    <tr className={`${m.status === 'READY' ? 'ready' : ''} ${chosen ? 'chosen' : ''}`}>
      <td>
        <div className="file-name">
          {m.mine && <input type="checkbox" aria-label={`Select ${m.filename}`} checked={chosen} onChange={(e) => select(m.id, e.target.checked, (e.nativeEvent as MouseEvent).shiftKey)} />}
          <FormatBadge format={m.format} />
          <div>
          {m.status === 'READY'
            ? <button type="button" className="link" onClick={open}>{m.filename}</button>
            : <span>{m.filename}</span>}
          {space && m.shared && <span className="tag shared">Shared with everyone</span>}
          {m.live.length > 0 && <a className="tag live" href={liveAddress(m.id)} title={`${m.live.join(', ')} ${m.live.length === 1 ? 'is' : 'are'} in the live session of this recording. Click to join`}><Icon name="live" size={13} /> Live: {m.live.length > 2 ? `${m.live.length} people` : m.live.join(', ')}</a>}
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
      <td className="muted">{new Date(m.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}{space && (space.members > 0 || !space.mine) && m.uploaded_by && <div className="small" title="Who has uploaded it">{m.uploaded_by}</div>}</td>
      <td className="right" title={m.status === 'READY' && m.duration_ns === null ? 'Known after the first signal is read' : undefined}>{m.duration_ns !== null ? `${formatSeconds(m.duration_ns, 1)} s` : '–'}</td>
      <td className="right">{formatBytes(m.size_bytes)}</td>
      <td><StatusCell m={m} refresh={refreshFiles} /></td>
      <td>{m.keep ? 'Kept' : m.expires_at ? new Date(m.expires_at).toLocaleDateString('en-GB', { dateStyle: 'medium' }) : '–'}</td>
      <td className="actions">
        {!confirming && !moving && (m.status === 'READY' || m.status === 'FAILED') &&
          <IconButton icon="download" label={`Download ${m.filename}`} disabled={save.isPending} onClick={() => save.mutate()} />}
        {!m.mine ? null : confirming ? (
          <>
            <button type="button" className="danger" onClick={() => act.mutate(() => api.remove(m.id))}>Delete file</button>
            <button type="button" onClick={() => setConfirming(false)}>Cancel</button>
          </>
        ) : moving ? (
          <>
            <select aria-label={`Move ${m.filename} to`} value="" disabled={act.isPending} autoFocus onChange={(e) => moveTo(e.target.value)}>
              <option value="" disabled>Move to</option>
              {targets.map((w) => <option key={w.id} value={w.id}>{w.name}{!w.mine && ` (${w.owner})`}</option>)}
            </select>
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
            {targets.length > 0 && m.status === 'READY' &&
              <IconButton icon="move" label="Move to another workspace" onClick={() => setMoving(true)} />}
            {space?.role === 'owner' && m.status === 'READY' &&
              <IconButton icon="share" className={m.shared ? 'on' : ''} aria-pressed={m.shared}
                label={m.shared ? 'Stop sharing' : 'Share with everyone who can sign in (view only)'}
                onClick={() => act.mutate(() => api.change(m.id, { shared: !m.shared }))} />}
            {m.status === 'READY' &&
              <IconButton icon="pin" className={m.keep ? 'on' : ''} aria-pressed={m.keep}
                label={m.keep ? 'Allow automatic deletion' : 'Keep this file'}
                onClick={() => act.mutate(() => api.change(m.id, { keep: !m.keep }))} />}
            <IconButton icon="trash" label={`Delete ${m.filename}`} disabled={act.isPending}
              onClick={() => (m.status === 'READY' ? act.mutate(() => api.remove(m.id).then(() => offerRestore([m]))) : setConfirming(true))} />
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
        </>
      )
    case 'INDEXING':
      return (
        <span className="status">{m.format === 'zip' ? 'Unpacking' : 'Reading'}
          <span className="meter second"><i style={{ width: `${m.progress * 100}%` }} /></span>
          <span className="percent">{Math.floor(m.progress * 100)}%</span>
        </span>
      )
    case 'QUEUED': return <span>Waiting</span>
    case 'UPLOADING': return <span className="muted">{Math.floor(m.progress * 100)}% uploaded</span>
    case 'CANCELED': return <span className="muted">Stopped</span>
    case 'FAILED': return <span className="error-text">{m.error ?? 'Failed'}</span>
  }
}
