import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Measurement, StorageUsage } from '../../api/types'
import { formatBytes, formatCount, formatSeconds, formatStart } from '../../shared/format'
import { FormatBadge, Icon, IconButton, Notice, ThemeButton } from '../../shared/ui'
import { Guide } from '../guide/Guide'
import { UserMenu, useMe } from '../login/Login'
import { useLayout } from '../workspace/shortcuts'
import { origin } from './archive'
import { droppedFiles } from './dropped'
import { type Sorting, sortFiles } from './sort'
import { UploadList, useMeasurements } from './UploadList'
import { ACCEPT, addFiles, useUploads } from './uploads'

export function FilesPage() {
  const client = useQueryClient()
  const uploads = useUploads((s) => s.uploads)
  const [over, setOver] = useState(false)
  const [problems, setProblems] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)
  const choose = () => input.current?.click()

  const files = useMeasurements()
  const usage = useQuery({ queryKey: ['usage'], queryFn: api.usage, refetchInterval: 15_000 })
  const user = useMe().data?.user
  const refresh = () => {
    client.invalidateQueries({ queryKey: ['measurements'] })
    client.invalidateQueries({ queryKey: ['usage'] })
  }
  useEffect(() => useUploads.setState({ open: false }), []) // this page always shows the list

  const start = async (list: File[] | Promise<File[]>) => setProblems(await addFiles(await list))

  // Uploads of this tab have their own row until the server is done with them.
  const own = new Set(uploads.map((u) => u.id))
  const rows = files.data?.filter((m) => !(own.has(m.id) && m.status !== 'READY' && m.status !== 'FAILED'))

  const [search, setSearch] = useState('')
  const [sorting, setSorting] = useState<Sorting>({ by: 'created', down: true })
  const found = rows && sortFiles(rows.filter((m) => `${m.filename} ${m.archive_path ?? ''} ${m.owner ?? ''}`.toLowerCase().includes(search.trim().toLowerCase())), sorting)
  const limit = formatBytes(usage.data?.max_upload_bytes ?? 10e9)
  const days = usage.data?.expire_days ?? 14
  const nothing = rows?.length === 0 && uploads.length === 0
  const head = (by: Sorting['by'], label: string, right = false) => <SortHead by={by} right={right} sorting={sorting} set={setSorting}>{label}</SortHead>

  return (
    <div className={`files ${over ? 'over' : ''}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(true) } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={(e) => { e.preventDefault(); setOver(false); start(droppedFiles(e.dataTransfer)) }}>
      <header className="appbar">
        <Icon name="wave" size={20} />
        <h1>Measurement Viewer</h1>
        <span className="spacer" />
        <button type="button" onClick={() => useLayout.setState({ guide: 'start' })}><Icon name="guide" /> Guide</button>
        <ThemeButton />
        <UserMenu />
      </header>

      <main>
        <div className="files-head">
          <h2>Recordings</h2>
          <label className="search">
            <Icon name="search" />
            <input type="search" placeholder="Search files" aria-label="Search files" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <span className="spacer" />
          {usage.data && <Capacity usage={usage.data} />}
          <button type="button" className="primary" onClick={choose}><Icon name="upload" /> Upload</button>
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

        <UploadList />

        {nothing ? (
          <button type="button" className="first-file" onClick={choose}>
            <Icon name="upload" size={28} />
            <strong>Drop a recording here, or click to choose one</strong>
            <span>MF4, MDF, BLF or ASC, up to {limit}, also in ZIP files and whole folders. DBC files go to your library.</span>
          </button>
        ) : found && (
          <table className="file-table">
            <thead>
              <tr>{head('name', 'File')}{user && <th>Owner</th>}{head('recorded', 'Recorded')}{head('created', 'Uploaded')}{head('length', 'Length', true)}{head('size', 'Size', true)}<th>Status</th><th>Deleted on</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {found.map((m) => <FileRow key={m.id} m={m} refresh={refresh} login={!!user} choose={choose} />)}
              {found.length === 0 && search && <tr><td colSpan={9} className="empty">No file matches “{search}”.</td></tr>}
            </tbody>
          </table>
        )}
        <p className="muted hint">
          Drop files or folders anywhere on this page to upload them. A ZIP uploads faster and can hold several recordings. You can work with other recordings meanwhile. They are deleted {days} days after they were last opened, so keep your originals.
        </p>
      </main>
      <Guide />
      {over && <div className="drop-hint"><Icon name="upload" size={28} /> Drop to upload</div>}
    </div>
  )
}

function SortHead({ by, right, sorting, set, children }: { by: Sorting['by']; right: boolean; sorting: Sorting; set: (s: Sorting) => void; children: ReactNode }) {
  const on = sorting.by === by
  return (
    <th className={right ? 'right' : ''} aria-sort={on ? (sorting.down ? 'descending' : 'ascending') : undefined}>
      <button type="button" className="sort" onClick={() => set({ by, down: on ? !sorting.down : by !== 'name' })}>
        {children}{on && <Icon name={sorting.down ? 'down' : 'up'} size={12} />}
      </button>
    </th>
  )
}

/** The user's own limit when there is a login, otherwise the disk of the server. */
function Capacity({ usage }: { usage: StorageUsage }) {
  const own = usage.quota_bytes !== null
  const used = own ? usage.own_bytes! : usage.total_bytes - usage.free_bytes
  const total = own ? usage.quota_bytes! : usage.total_bytes
  const tone = usage.blocked ? 'critical' : usage.warning ? 'warning' : ''
  return (
    <div className="capacity" title={`Server disk: ${formatBytes(usage.free_bytes)} free of ${formatBytes(usage.total_bytes)}`}>
      <span>{own ? 'Your files' : 'Server disk'} <b>{formatBytes(used)}</b> of {formatBytes(total)}</span>
      <span className={`meter ${tone}`}><i style={{ width: `${Math.min(100, (used / total) * 100)}%` }} /></span>
    </div>
  )
}

function FileRow({ m, refresh, login, choose }: { m: Measurement; refresh: () => void; login: boolean; choose: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const act = useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: refresh })
  const open = () => { location.hash = `#/m/${m.id}` }
  const canLog = m.format === 'blf' || m.format === 'asc'
  return (
    <tr className={m.status === 'READY' ? 'ready' : ''}>
      <td>
        <FormatBadge format={m.format} />
        <div>
        {m.status === 'READY'
          ? <button type="button" className="link" onClick={open}>{m.filename}</button>
          : <span>{m.filename}</span>}
        {(m.frame_count !== null || m.archive_path) && (
          <div className="muted small">
            {[m.frame_count !== null && `${formatCount(m.frame_count)} CAN frames`, m.archive_path && `from ${origin(m)}`].filter(Boolean).join(', ')}
          </div>
        )}
        </div>
      </td>
      {login && <td>{m.mine ? <>You{m.shared && <span className="tag shared">Shared</span>}</> : m.owner}</td>}
      <td className="muted">{m.start_time_ns ? formatStart(m.start_time_ns, !canLog) : '–'}</td>
      <td className="muted">{new Date(m.created_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}</td>
      <td className="right" title={m.status === 'READY' && m.duration_ns === null ? 'Known after the first signal is read' : undefined}>{m.duration_ns !== null ? `${formatSeconds(m.duration_ns, 1)} s` : '–'}</td>
      <td className="right">{formatBytes(m.size_bytes)}</td>
      <td><StatusCell m={m} /></td>
      <td>{m.keep ? 'Kept' : m.expires_at ? new Date(m.expires_at).toLocaleDateString('en-GB', { dateStyle: 'medium' }) : '–'}</td>
      <td className="actions">
        {!m.mine ? null : confirming ? (
          <>
            <button type="button" className="danger" onClick={() => act.mutate(() => api.remove(m.id))}>Delete file</button>
            <button type="button" onClick={() => setConfirming(false)}>Cancel</button>
          </>
        ) : (
          <>
            {m.status === 'UPLOADING' &&
              <button type="button" onClick={choose} title="Choose the same file again. What has already arrived is not sent twice.">Continue</button>}
            {(m.status === 'QUEUED' || m.status === 'INDEXING') &&
              <button type="button" onClick={() => act.mutate(() => api.cancel(m.id))}>Stop</button>}
            {(m.status === 'FAILED' || m.status === 'CANCELED') &&
              <IconButton icon="retry" label="Process again" onClick={() => act.mutate(() => api.retry(m.id))} />}
            {login && m.status === 'READY' &&
              <IconButton icon="share" className={m.shared ? 'on' : ''} aria-pressed={m.shared}
                label={m.shared ? 'Stop sharing' : 'Share with everyone who can sign in (view only)'}
                onClick={() => act.mutate(() => api.change(m.id, { shared: !m.shared }))} />}
            {m.status === 'READY' &&
              <IconButton icon="pin" className={m.keep ? 'on' : ''} aria-pressed={m.keep}
                label={m.keep ? 'Allow automatic deletion' : 'Keep this file'}
                onClick={() => act.mutate(() => api.change(m.id, { keep: !m.keep }))} />}
            <IconButton icon="trash" label={`Delete ${m.filename}`} onClick={() => setConfirming(true)} />
          </>
        )}
        {act.error && <div className="error-text small">{act.error.message}</div>}
      </td>
    </tr>
  )
}

function StatusCell({ m }: { m: Measurement }) {
  switch (m.status) {
    case 'READY':
      return m.warnings.length
        ? <span className="status" title={m.warnings.join('\n')}><Icon name="warning" size={14} /> Ready, {m.warnings.length} note{m.warnings.length > 1 ? 's' : ''}</span>
        : <span>Ready</span>
    case 'INDEXING':
      return (
        <span className="status">{m.format === 'zip' ? 'Unpacking' : 'Reading'}
          <span className="meter"><i style={{ width: `${m.progress * 100}%` }} /></span>
          <span className="percent">{Math.floor(m.progress * 100)}%</span>
        </span>
      )
    case 'QUEUED': return <span>Waiting</span>
    case 'UPLOADING': return <span className="muted">{Math.floor(m.progress * 100)}% uploaded</span>
    case 'CANCELED': return <span className="muted">Stopped</span>
    case 'FAILED': return <span className="error-text">{m.error ?? 'Failed'}</span>
  }
}
