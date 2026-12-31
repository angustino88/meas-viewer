import { useMutation } from '@tanstack/react-query'
import { type DragEvent, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { ComingVideo, Measurement, RecordingVideo } from '../../api/types'
import { formatSeconds, parseSeconds } from '../../shared/format'
import { Empty, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { VIDEOS } from '../../shared/videos'
import { addFiles, isUnfinished, useUploads } from '../files/uploads'
import { useWorkspace } from '../workspace/store'
import { stopPlay, usePlay } from './play'
import { TimeNow, Timeline, Transport } from './Transport'
import { type Aim, aim, isBusy, reloadVideo, useVideo } from './watch'

/** The video that was recorded together with the signals. It shows the time of the active probe, or that of P1 `withCar`, because the car is always at P1. */
export function VideoPanel({ m, withCar = false }: { m: Measurement; withCar?: boolean }) {
  const { data, error } = useVideo(m.id)
  const [problem, setProblem] = useState<string | null>(null)
  const [over, setOver] = useState(false) // a file is held over the empty panel
  const files = useRef<HTMLInputElement>(null)
  const upload = useUploads((s) => s.uploads.filter((u) => u.videoOf === m.id).at(-1))
  const phase = upload?.phase
  useEffect(() => { if (phase) void reloadVideo(m.id) }, [phase, m.id])
  const act = useMutation({ mutationFn: (f: () => Promise<unknown>) => f(), onSettled: () => reloadVideo(m.id) })
  if (!data) return error ? <Notice tone="error">{error.message}</Notice> : <Spinner label="Loading the video" />

  const { video, coming, waiting } = data
  const sending = !!upload && (isUnfinished(upload) || upload.phase === 'paused')
  const busy = sending || isBusy(coming?.status)
  const choose = () => files.current!.click()
  async function add(file: File) {
    setProblem((await addFiles([file], m.workspace_id!, null, m.id))[0] ?? null)
  }
  const failed = upload?.phase === 'failed' ? upload.error : problem ?? act.error?.message
  return (
    <div className="watch">
      <input ref={files} type="file" hidden aria-label="Video of this recording" accept={VIDEOS.map((x) => `.${x}`).join(',')} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void add(file) }} />
      {video && (
        <div className="xy-tools">
          <span className="watch-name" title={video.filename}><Icon name="video" /> {video.filename}</span>
          <span className="spacer" />
          {m.mine && (
            <>
              <Start key={video.id} at={video.start_ns} set={(ns) => act.mutate(() => api.moveVideo(m.id, ns))} />
              <button type="button" disabled={busy} onClick={choose}>Replace</button>
              <IconButton icon="trash" label="Remove the video from this recording" disabled={act.isPending} onClick={() => { if (confirm(`Remove the video “${video.filename}”? It cannot be restored.`)) act.mutate(() => api.removeVideo(m.id)) }} />
            </>
          )}
        </div>
      )}
      {failed && <Notice tone="error">{failed}</Notice>}
      {sending ? <p className="watch-coming" role="status">Uploading {upload.file.name}, {Math.floor((upload.sent / upload.file.size) * 100)}%</p>
        : coming && <Coming video={coming} mine={m.mine} remove={() => act.mutate(() => api.remove(coming.id))} />}
      {video ? <Picture key={video.id} measurementId={m.id} video={video} withCar={withCar} /> : (
        <div className={`watch-none${over ? ' over' : ''}`} {...(m.mine && !busy && {
          onDragOver: (e: DragEvent) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(true) } },
          onDragLeave: (e: DragEvent) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false) },
          onDrop: (e: DragEvent) => { e.preventDefault(); setOver(false); const file = e.dataTransfer.files[0]; if (file) void add(file) },
        })}>
          <Empty icon="video" action={m.mine && <button type="button" className="primary" disabled={busy} onClick={choose}>Add a video</button>}>
            {m.mine ? 'Add the video that was recorded together with these signals, or drop it here. It then follows the probe.' : 'The owner has not added a video.'}
          </Empty>
          {waiting.length > 0 && !busy && (
            <>
              <p>Or use one that is uploaded already and has no recording with its name:</p>
              <ul>{waiting.map((v) => <li key={v.id}>{v.filename}<button type="button" disabled={act.isPending} onClick={() => act.mutate(() => api.takeVideo(m.id, v.id))}>Use it</button></li>)}</ul>
            </>
          )}
        </div>
      )}
    </div>
  )
}

/** One that is on its way to this recording. */
function Coming({ video: v, mine, remove }: { video: ComingVideo; mine: boolean; remove: () => void }) {
  const text = v.status === 'FAILED' ? v.error : v.status === 'CANCELED' ? 'Stopped' : v.status === 'UPLOADING' ? `${Math.floor(v.progress * 100)}% uploaded` : v.status === 'INDEXING' ? `Converting, ${Math.floor(v.progress * 100)}%` : 'Waiting to be converted'
  return (
    <p className="watch-coming" role="status">
      {v.filename}: <span className={v.status === 'FAILED' ? 'error-text' : ''}>{text}</span>
      {mine && <IconButton icon="close" label={isBusy(v.status) ? 'Stop and delete this video' : 'Remove this message'} onClick={remove} />}
    </p>
  )
}

/** For a camera that was started earlier or later than the recording. */
function Start({ at, set }: { at: number; set: (ns: number) => void }) {
  const [text, setText] = useState(formatSeconds(at, 3))
  useEffect(() => setText(formatSeconds(at, 3)), [at])
  function commit() {
    const value = parseSeconds(text, true)
    if (value === null) setText(formatSeconds(at, 3))
    else if (value !== at) set(value)
  }
  return (
    <label className="watch-start" title="Time in the recording at which the video begins. 0 when both were started together">
      Video starts at
      <input value={text} aria-label="Time in the recording at which the video starts, in seconds" onFocus={(e) => e.target.select()} onChange={(e) => setText(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); else if (e.key === 'Escape') setText(formatSeconds(at, 3)) }} />
      s
    </label>
  )
}

function Picture({ measurementId, video, withCar }: { measurementId: string; video: RecordingVideo; withCar: boolean }) {
  const player = useRef<HTMLVideoElement>(null)
  const [place, setPlace] = useState<Aim['place']>('inside')
  const [broken, setBroken] = useState(false)
  const known = useWorkspace((s) => !!s.probes)
  const active = useWorkspace((s) => s.activeProbe)
  const probe = withCar ? 'p1' : active
  const goTo = (ns: number) => { stopPlay(); const s = useWorkspace.getState(); s.setProbe(probe, ns); s.showProbe() }
  const { start_ns, duration_ns } = video
  useEffect(() => {
    const v = player.current!
    // Runs with each move of the probe. While the browser looks for a picture it gets no new time: only the
    // last one counts, and it is read again when the picture is there.
    const follow = () => {
      const { probes, activeProbe } = useWorkspace.getState()
      const { playing, speed } = usePlay.getState()
      if (!probes || v.readyState === 0) return
      const to = aim(probes[withCar ? 'p1' : activeProbe], { start_ns, duration_ns }, v.currentTime, playing ? speed : null)
      setPlace(to.place)
      if (to.rate === null) { if (!v.paused) v.pause() } else {
        v.playbackRate = to.rate
        if (v.paused) v.play().catch(() => {}) // paused again before it has begun
      }
      if (to.seek !== null && !v.seeking) v.currentTime = to.seek
    }
    follow()
    const stops = [useWorkspace.subscribe(follow), usePlay.subscribe(follow)]
    v.addEventListener('loadedmetadata', follow)
    v.addEventListener('seeked', follow)
    return () => { stops.forEach((stop) => stop()); v.removeEventListener('loadedmetadata', follow); v.removeEventListener('seeked', follow) }
  }, [start_ns, duration_ns, withCar])
  return (
    <>
      <div className="watch-picture">
        <video ref={player} src={api.videoFile(measurementId, video.id)} muted playsInline preload="auto" aria-label={`Video ${video.filename}`} onError={() => setBroken(true)} onLoadedData={() => setBroken(false)} />
        {broken ? <p role="alert">The video cannot be loaded. Check the connection, and open the tab again.</p>
          : !known ? <p>Add a signal to the graph. Then the video follows the probe.</p>
          : place !== 'inside' && (
            <p role="status">
              {place === 'before' ? 'The video starts later than the time of the probe.' : 'The video ends earlier than the time of the probe.'}
              {' '}<button type="button" className="link" onClick={() => goTo(place === 'before' ? start_ns : start_ns + duration_ns)}>{place === 'before' ? 'Go to its start' : 'Go to its end'}</button>
            </p>
          )}
      </div>
      <Transport whole>
        <Timeline measurementId={measurementId} video={video} probe={probe} />
        <TimeNow probe={probe} />
      </Transport>
    </>
  )
}
