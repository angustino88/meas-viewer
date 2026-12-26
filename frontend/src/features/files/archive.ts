import type { Measurement } from '../../api/types'
import { isVideo } from '../../shared/videos'

/** Where a recording was in its ZIP: `drives.zip/monday`. Loggers often give all files the same name. */
export const origin = (m: Pick<Measurement, 'archive_path'>) => m.archive_path?.split('/').slice(0, -1).join('/') ?? null

/** `drive_01` for `drive_01.avi`: a video goes to the recording with the same name. */
export const nameOnly = (filename: string) => filename.replace(/\.[^.]+$/, '')

export interface Unpacked {
  count: number
  ready: number
  failed: number // or stopped
  done: boolean
  progress: number // 0 to 1, of all recordings together
  only: Measurement | null // the recording, if there is just one
}

/** What has become of the recordings in an uploaded ZIP. Their videos come a little later. The server deletes the ZIP itself when everything is unpacked. */
export function unpacked(id: string, files: Measurement[]): Unpacked {
  const found = files.filter((m) => m.archive_id === id && !isVideo(m.format))
  const ready = found.filter((m) => m.status === 'READY').length
  const failed = found.filter((m) => m.status === 'FAILED' || m.status === 'CANCELED').length
  const read = found.reduce((n, m) => n + (m.status === 'INDEXING' ? m.progress : m.status === 'QUEUED' ? 0 : 1), 0)
  return {
    count: found.length, ready, failed,
    done: ready + failed === found.length,
    progress: found.length ? read / found.length : 1,
    only: found.length === 1 ? found[0]! : null,
  }
}

export function describe({ count, ready, failed, done }: Unpacked): string {
  if (!count) return 'Unpacked'
  const all = `${count} recording${count === 1 ? '' : 's'}`
  if (!done) return `Unpacked, ${ready} of ${all} ready`
  return failed ? `${ready} of ${all} ready, ${failed} could not be read` : `${all} ready`
}
