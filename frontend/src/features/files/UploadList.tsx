import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Measurement } from '../../api/types'
import { formatBytes, formatWait } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { FormatBadge, Icon, IconButton } from '../../shared/ui'
import { isVideo } from '../../shared/videos'
import { also } from '../spaces/spaces'
import { openFile } from '../workspace/openFiles'
import { describe, nameOnly, type Unpacked, unpacked } from './archive'
import { clearFinished, continueUpload, isUnfinished, pauseUpload, stopUpload, totals, type Upload, uploadAnyway, useUploads } from './uploads'

const BUSY = new Set(['UPLOADING', 'QUEUED', 'INDEXING'])

export const useMeasurements = (enabled = true) => useQuery({
  queryKey: ['measurements'],
  queryFn: () => api.measurements(also()),
  enabled,
  refetchInterval: (q) => (q.state.data?.some((m) => BUSY.has(m.status)) ? 1000 : q.state.data?.some((m) => m.checks?.state === 'PENDING') ? 2000 : q.state.data?.some((m) => m.working.some((x) => !x.paused)) ? 3000 : 15_000),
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
        {uploads.map((u) => {
          const m = files.data?.find((m) => m.id === u.id)
          const zip = !m && files.data && u.phase === 'sent' && typeOf(u) === 'zip' ? unpacked(u.id!, files.data) : null
          const added = !m && files.data && u.phase === 'sent' && isVideo(typeOf(u)) ? { to: files.data.find((x) => x.video?.id === u.id) ?? null } : null
          return <UploadRow key={u.key} u={u} m={m} zip={zip} added={added} />
        })}
      </ul>
    </section>
  )
}

const typeOf = (u: Upload) => u.file.name.split('.').pop()!.toLowerCase()

/** `m` is what the server has made of the upload. A ZIP disappears there for its recordings, `zip`, and a video goes to its recording, `added`. */
interface Row { u: Upload; m?: Measurement; zip: Unpacked | null; added: { to: Measurement | null } | null }

function UploadRow({ u, m, zip, added }: Row) {
  const part = u.phase === 'sent' ? (m?.status === 'READY' || added ? 1 : zip?.progress ?? m?.progress ?? 0) : u.file.size ? u.sent / u.file.size : 0
  const moving = isUnfinished(u) || u.phase === 'paused' || (u.phase === 'sent' && m?.status !== 'READY' && m?.status !== 'FAILED' && m?.status !== 'WAITING' && !zip?.done && !added)
  const failed = u.phase === 'failed' || m?.status === 'FAILED' || (zip?.done && zip.failed > 0)
  const ready = u.phase === 'sent' && (m?.status === 'READY' || added || (zip?.done && !failed))
  const stuck = u.phase === 'waiting' || u.phase === 'duplicate' || m?.status === 'WAITING'
  return (
    <li className={`upload ${u.phase}`}>
      <FormatBadge format={typeOf(u)} />
      <div className="upload-main">
        <span className="name" title={u.file.name}>{u.file.name}</span>
        <span className={`small ${failed ? 'error-text' : ready ? 'good' : stuck ? 'warned' : 'muted'}`} role="status"><Status u={u} m={m} zip={zip} added={added} /></span>
      </div>
      {moving && u.phase !== 'queued' && (
        <>
          <span className={`meter ${u.phase === 'sent' ? 'second' : ''}`} role="progressbar" aria-label={u.file.name} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.floor(part * 100)}><i style={{ width: `${part * 100}%` }} /></span>
          <span className="percent">{Math.floor(part * 100)}%</span>
        </>
      )}
      <Actions u={u} m={m} zip={zip} added={added} />
    </li>
  )
}

function Status({ u, m, zip, added }: Row) {
  switch (u.phase) {
    case 'queued': return <>Waiting for its turn, {formatBytes(u.file.size)}</>
    case 'checking': return <>Checking the file</>
    case 'uploading': return <>{formatBytes(u.sent)} of {formatBytes(u.file.size)}{u.speed ? `, ${formatBytes(u.speed)}/s, ${formatWait((u.file.size - u.sent) / u.speed)} left` : ''}</>
    case 'waiting': return <><Icon name="offline" size={13} /> No connection. The upload will resume automatically</>
    case 'paused': return <>Paused at {formatBytes(u.sent)} of {formatBytes(u.file.size)}</>
    case 'duplicate': return <>You have this file already{u.duplicate!.archive_path ? ', unpacked' : u.duplicate!.filename !== u.file.name && `, as ${u.duplicate!.filename}`}</>
    case 'failed': return <>{u.error}</>
    case 'sent':
      if (zip) return <>{describe(zip)}</>
      if (typeOf(u) === 'zip' && m?.status !== 'FAILED') return <>{m?.status === 'INDEXING' ? 'Unpacking the files' : 'Waiting to be unpacked'}</>
      if (m?.status === 'FAILED') return <>{m.error}</>
      if (added) return <><Icon name="check" size={13} /> {added.to ? `The video of ${added.to.filename}` : 'Added to its recording'}</>
      if (m?.status === 'WAITING') return <>Waiting for the recording {nameOnly(m.filename)}. Upload it too</>
      if (isVideo(typeOf(u))) return <>{m?.status === 'INDEXING' ? 'Converting the video' : 'Waiting to be converted'}</>
      return <>{m?.status === 'READY' ? <><Icon name="check" size={13} /> Ready</> : m?.status === 'INDEXING' ? 'Reading the file' : 'Waiting to be read'}</>
  }
}

function Actions({ u, m, zip, added }: Row) {
  const open = (m: Measurement) => { openFile(m); useUploads.setState({ open: false }) }
  const stop = <IconButton icon="close" label={u.phase === 'sent' || u.phase === 'duplicate' ? 'Remove from this list' : 'Stop and delete this upload'} onClick={() => stopUpload(u.key)} />
  const ready = [m, zip?.only, added?.to].find((x) => x?.status === 'READY')
  switch (u.phase) {
    case 'checking': case 'uploading': case 'waiting':
      return <><IconButton icon="pause" label="Pause" onClick={() => pauseUpload(u.key)} />{stop}</>
    case 'paused': return <><IconButton icon="play" label="Continue" onClick={() => continueUpload(u.key)} />{stop}</>
    case 'failed': return <><IconButton icon="retry" label="Try again" onClick={() => continueUpload(u.key)} />{stop}</>
    case 'duplicate': return <><button type="button" onClick={() => open(u.duplicate!)} disabled={u.duplicate!.status !== 'READY'}>Open it</button><button type="button" onClick={() => uploadAnyway(u.key)}>Upload anyway</button>{stop}</>
    case 'sent': return <>{ready && <button type="button" onClick={() => open(ready)}>Open</button>}{stop}</>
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
      <button type="button" aria-expanded={open} className={problem ? 'problem' : count ? 'busy' : 'finished'} onClick={() => useUploads.setState({ open: !open })}>
        <Icon name={problem ? 'warning' : count ? 'upload' : 'check'} />
        {count ? `${count} upload${count === 1 ? '' : 's'}, ${Math.floor((sent / Math.max(bytes, 1)) * 100)}%` : 'Uploads'}
      </button>
    }>
      <UploadList />
    </Popup>
  )
}
