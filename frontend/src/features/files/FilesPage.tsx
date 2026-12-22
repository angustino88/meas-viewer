import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Measurement, StorageUsage } from '../../api/types'
import { formatBytes, formatCount, formatSeconds, formatStart } from '../../shared/format'
import { FormatBadge, Icon, IconButton, Notice, ThemeButton } from '../../shared/ui'
import { UserMenu, useMe } from '../login/Login'
import { uploadFile } from './upload'

interface Upload {
  key: number
  file: File
  progress: number
  error: string | null
  controller: AbortController
}

const ACCEPT = ['mf4', 'mdf', 'blf', 'asc']
const BUSY = new Set(['UPLOADING', 'QUEUED', 'INDEXING'])
let nextKey = 1

export function FilesPage() {
  const client = useQueryClient()
  const [uploads, setUploads] = useState<Upload[]>([])
  const [over, setOver] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const files = useQuery({
    queryKey: ['measurements'],
    queryFn: api.measurements,
    refetchInterval: (q) => (q.state.data?.some((m) => BUSY.has(m.status)) ? 1000 : 15_000),
  })
  const usage = useQuery({ queryKey: ['usage'], queryFn: api.usage, refetchInterval: 15_000 })
  const user = useMe().data?.user
  const refresh = () => {
    client.invalidateQueries({ queryKey: ['measurements'] })
    client.invalidateQueries({ queryKey: ['usage'] })
  }

  function change(key: number, patch: Partial<Upload>) {
    setUploads((list) => list.map((u) => (u.key === key ? { ...u, ...patch } : u)))
  }
  const drop = (key: number) => setUploads((list) => list.filter((u) => u.key !== key))

  async function run(upload: Upload) {
    try {
      await uploadFile(upload.file, (progress) => change(upload.key, { progress }), upload.controller.signal)
      drop(upload.key)
    } catch (error) {
      if (upload.controller.signal.aborted) drop(upload.key)
      else change(upload.key, { error: (error as Error).message })
    }
    refresh()
  }

  function start(list: FileList | File[]) {
    const chosen = [...list]
    const good = chosen.filter((f) => ACCEPT.includes(f.name.split('.').pop()!.toLowerCase()) && f.size > 0)
    const bad = chosen.filter((f) => !good.includes(f))
    setMessage(bad.length ? `Not uploaded: ${bad.map((f) => f.name).join(', ')}. Choose MF4, MDF, BLF or ASC files that are not empty.` : null)
    const added = good.map((file) => ({ key: nextKey++, file, progress: 0, error: null, controller: new AbortController() }))
    setUploads((current) => [...current, ...added])
    added.forEach(run)
  }

  function retry(upload: Upload) {
    const again = { ...upload, error: null, controller: new AbortController() }
    change(upload.key, again)
    run(again)
  }

  // Uploads started in this tab have their own row; hide their server-side twin.
  const uploading = new Set(uploads.map((u) => u.file.name))
  const rows = files.data?.filter((m) => !(m.status === 'UPLOADING' && uploading.has(m.filename)))

  const [search, setSearch] = useState('')
  const found = rows?.filter((m) => `${m.filename} ${m.owner ?? ''}`.toLowerCase().includes(search.trim().toLowerCase()))
  const limit = formatBytes(usage.data?.max_upload_bytes ?? 10e9)
  const days = usage.data?.expire_days ?? 14
  const nothing = rows?.length === 0 && uploads.length === 0

  return (
    <div className={`files ${over ? 'over' : ''}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(true) } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={(e) => { e.preventDefault(); setOver(false); start(e.dataTransfer.files) }}>
      <header className="appbar">
        <Icon name="wave" size={20} />
        <h1>Measurement Viewer</h1>
        <span className="spacer" />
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
          <button type="button" className="primary" onClick={() => input.current?.click()}><Icon name="upload" /> Upload</button>
          <input ref={input} type="file" multiple hidden accept={ACCEPT.map((x) => '.' + x).join(',')}
            onChange={(e) => { start(e.target.files ?? []); e.target.value = '' }} />
        </div>

        {message && <Notice tone="warning">{message}</Notice>}
        {usage.data?.warning && (
          <Notice tone={usage.data.blocked ? 'error' : 'warning'}>
            {usage.data.blocked
              ? 'The disk is almost full, so new uploads are blocked. Delete files you no longer need.'
              : 'The disk is filling up. Please delete files you no longer need.'}
          </Notice>
        )}
        {files.error && <Notice tone="error">{files.error.message}</Notice>}

        {uploads.length > 0 && (
          <ul className="uploads">
            {uploads.map((u) => (
              <li key={u.key}>
                <FormatBadge format={u.file.name.split('.').pop()!.toLowerCase()} />
                <span className="name">{u.file.name}</span>
                {u.error ? (
                  <>
                    <span className="error-text">{u.error}</span>
                    <IconButton icon="retry" label="Continue upload" onClick={() => retry(u)} />
                  </>
                ) : (
                  <>
                    <span className="muted">{formatBytes(u.file.size * u.progress)} of {formatBytes(u.file.size)}</span>
                    <span className="meter"><i style={{ width: `${u.progress * 100}%` }} /></span>
                    <span className="percent">{Math.floor(u.progress * 100)}%</span>
                  </>
                )}
                <IconButton icon="close" label="Stop upload" onClick={() => { u.controller.abort(); if (u.error) drop(u.key) }} />
              </li>
            ))}
          </ul>
        )}

        {nothing ? (
          <button type="button" className="first-file" onClick={() => input.current?.click()}>
            <Icon name="upload" size={28} />
            <strong>Drop a recording here, or click to choose one</strong>
            <span>MF4, MDF, BLF or ASC, up to {limit}</span>
          </button>
        ) : found && (
          <table className="file-table">
            <thead>
              <tr><th>File</th>{user && <th>Owner</th>}<th>Recorded</th><th className="right">Length</th><th className="right">Size</th><th>Status</th><th>Deleted on</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {found.map((m) => <FileRow key={m.id} m={m} refresh={refresh} login={!!user} />)}
              {found.length === 0 && <tr><td colSpan={8} className="empty">No file matches “{search}”.</td></tr>}
            </tbody>
          </table>
        )}
        <p className="muted hint">
          Drop files anywhere on this page to upload them. They are deleted {days} days after they were last opened, so keep your originals.
        </p>
      </main>
      {over && <div className="drop-hint"><Icon name="upload" size={28} /> Drop to upload</div>}
    </div>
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

function FileRow({ m, refresh, login }: { m: Measurement; refresh: () => void; login: boolean }) {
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
        {m.frame_count !== null && <div className="muted small">{formatCount(m.frame_count)} CAN frames</div>}
        </div>
      </td>
      {login && <td>{m.mine ? <>You{m.shared && <span className="tag shared">Shared</span>}</> : m.owner}</td>}
      <td className="muted">{m.start_time_ns ? formatStart(m.start_time_ns, !canLog) : '–'}</td>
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
        <span className="status">Reading
          <span className="meter"><i style={{ width: `${m.progress * 100}%` }} /></span>
          <span className="percent">{Math.floor(m.progress * 100)}%</span>
        </span>
      )
    case 'QUEUED': return <span>Waiting</span>
    case 'UPLOADING': return <span className="muted">Upload not finished</span>
    case 'CANCELED': return <span className="muted">Stopped</span>
    case 'FAILED': return <span className="error-text">{m.error ?? 'Failed'}</span>
  }
}
