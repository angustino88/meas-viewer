import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { formatBytes, formatWait } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { FormatBadge, Icon, IconButton } from '../../shared/ui'
import { clearFinished, continueUpload, isUnfinished, pauseUpload, stopUpload, totals, type Upload, uploadAnyway, useUploads } from './uploads'

const BUSY = new Set(['UPLOADING', 'QUEUED', 'INDEXING'])

export const useMeasurements = (enabled = true) => useQuery({
  queryKey: ['measurements'],
  queryFn: api.measurements,
  enabled,
  refetchInterval: (q) => (q.state.data?.some((m) => BUSY.has(m.status)) ? 1000 : 15_000),
})

/** The uploads of this tab, from the queue until the recording can be opened. */
export function UploadList() {
  const uploads = useUploads((s) => s.uploads)
  const files = useMeasurements(uploads.length > 0)
  if (!uploads.length) return null
  const { count, bytes, sent, speed, seconds } = totals(uploads)
  const finished = uploads.length - count - uploads.filter((u) => u.phase === 'failed').length
  return (
    <section className="uploads" aria-label="Uploads">
      <header>
        <b>{count ? `Uploading ${count} file${count === 1 ? '' : 's'}` : 'Uploads'}</b>
        {count > 0 && <span className="muted">{formatBytes(sent)} of {formatBytes(bytes)}{speed > 0 && `, ${formatBytes(speed)}/s`}{seconds !== null && `, ${formatWait(seconds)} left`}</span>}
        <span className="spacer" />
        {finished > 0 && <button type="button" onClick={clearFinished}>Clear finished</button>}
      </header>
      <ul>
        {uploads.map((u) => <UploadRow key={u.key} upload={u} m={files.data?.find((m) => m.id === u.id)} />)}
      </ul>
    </section>
  )
}

function UploadRow({ upload: u, m }: { upload: Upload; m?: Measurement }) {
  const part = u.phase === 'sent' ? (m?.status === 'READY' ? 1 : m?.progress ?? 0) : u.file.size ? u.sent / u.file.size : 0
  const moving = isUnfinished(u) || u.phase === 'paused' || (u.phase === 'sent' && m?.status !== 'READY' && m?.status !== 'FAILED')
  const failed = u.phase === 'failed' || m?.status === 'FAILED'
  return (
    <li className={`upload ${u.phase}`}>
      <FormatBadge format={u.file.name.split('.').pop()!.toLowerCase()} />
      <div className="upload-main">
        <span className="name" title={u.file.name}>{u.file.name}</span>
        <span className={failed ? 'error-text small' : 'muted small'} role="status"><Status u={u} m={m} /></span>
      </div>
      {moving && u.phase !== 'queued' && (
        <>
          <span className={`meter ${u.phase === 'sent' ? 'second' : ''}`} role="progressbar" aria-label={u.file.name} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.floor(part * 100)}><i style={{ width: `${part * 100}%` }} /></span>
          <span className="percent">{Math.floor(part * 100)}%</span>
        </>
      )}
      <Actions u={u} m={m} />
    </li>
  )
}

function Status({ u, m }: { u: Upload; m?: Measurement }) {
  switch (u.phase) {
    case 'queued': return <>Waiting for its turn, {formatBytes(u.file.size)}</>
    case 'checking': return <>Checking the file</>
    case 'uploading': return <>{formatBytes(u.sent)} of {formatBytes(u.file.size)}{u.speed ? `, ${formatBytes(u.speed)}/s, ${formatWait((u.file.size - u.sent) / u.speed)} left` : ''}</>
    case 'waiting': return <><Icon name="offline" size={13} /> No connection. The upload continues by itself</>
    case 'paused': return <>Paused at {formatBytes(u.sent)} of {formatBytes(u.file.size)}</>
    case 'duplicate': return <>You have this file already{u.duplicate!.filename !== u.file.name && `, as ${u.duplicate!.filename}`}</>
    case 'failed': return <>{u.error}</>
    case 'sent':
      if (m?.status === 'FAILED') return <>{m.error}</>
      return <>{m?.status === 'READY' ? 'Ready' : m?.status === 'INDEXING' ? 'Reading the file' : 'Waiting to be read'}</>
  }
}

function Actions({ u, m }: { u: Upload; m?: Measurement }) {
  const open = (id: string) => { location.hash = `#/m/${id}`; useUploads.setState({ open: false }) }
  const stop = <IconButton icon="close" label={u.phase === 'sent' || u.phase === 'duplicate' ? 'Remove from this list' : 'Stop and delete this upload'} onClick={() => stopUpload(u.key)} />
  switch (u.phase) {
    case 'checking': case 'uploading': case 'waiting':
      return <><IconButton icon="pause" label="Pause" onClick={() => pauseUpload(u.key)} />{stop}</>
    case 'paused': return <><IconButton icon="play" label="Continue" onClick={() => continueUpload(u.key)} />{stop}</>
    case 'failed': return <><IconButton icon="retry" label="Try again" onClick={() => continueUpload(u.key)} />{stop}</>
    case 'duplicate': return <><button type="button" onClick={() => open(u.duplicate!.id)} disabled={u.duplicate!.status !== 'READY'}>Open it</button><button type="button" onClick={() => uploadAnyway(u.key)}>Upload anyway</button>{stop}</>
    case 'sent': return <>{m?.status === 'READY' && <button type="button" onClick={() => open(u.id!)}>Open</button>}{stop}</>
    default: return stop
  }
}

/** For pages without the list: how far the uploads are, and the list on a click. */
export function UploadsButton() {
  const { uploads, open } = useUploads()
  if (!uploads.length) return null
  const { count, bytes, sent } = totals(uploads)
  const problem = uploads.some((u) => u.phase === 'failed' || u.phase === 'waiting' || u.phase === 'duplicate')
  return (
    <Popup open={open} onClose={() => useUploads.setState({ open: false })} width={560} button={
      <button type="button" aria-expanded={open} className={problem ? 'problem' : ''} onClick={() => useUploads.setState({ open: !open })}>
        <Icon name={problem ? 'warning' : count ? 'upload' : 'check'} />
        {count ? `${count} upload${count === 1 ? '' : 's'}, ${Math.floor((sent / Math.max(bytes, 1)) * 100)}%` : 'Uploads'}
      </button>
    }>
      <UploadList />
    </Popup>
  )
}
