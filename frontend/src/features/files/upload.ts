import { ApiError, api, request } from '../../api/client'

const PARALLEL = 3
const ATTEMPTS = 6

const resumeKey = (file: File) => `upload:${file.name}:${file.size}:${file.lastModified}`

function remember(file: File, id: string | null) {
  try {
    if (id) localStorage.setItem(resumeKey(file), id)
    else localStorage.removeItem(resumeKey(file))
  } catch {
    // Private mode: the upload works, it just cannot be resumed after a reload.
  }
}

async function begin(file: File) {
  let earlier: string | null = null
  try {
    earlier = localStorage.getItem(resumeKey(file))
  } catch { /* see remember() */ }
  if (earlier) {
    try {
      return await api.uploadState(earlier)
    } catch {
      remember(file, null) // finished, expired or deleted
    }
  }
  const state = await api.startUpload(file.name, file.size)
  remember(file, state.id)
  return state
}

/** Uploads in chunks. Choosing the same file again continues an interrupted upload. */
export async function uploadFile(file: File, onProgress: (fraction: number) => void, signal: AbortSignal) {
  const state = await begin(file)
  const received = new Set(state.received)
  const waiting = Array.from({ length: state.total_chunks }, (_, i) => i).filter((i) => !received.has(i))
  let done = received.size
  const report = () => onProgress(done / state.total_chunks)
  report()

  async function sendChunk(index: number) {
    const start = index * state.chunk_bytes
    const body = file.slice(start, start + state.chunk_bytes)
    for (let attempt = 1; ; attempt++) {
      try {
        await request<void>(`/measurements/uploads/${state.id}/chunks/${index}`, { method: 'PUT', body, signal })
        return
      } catch (error) {
        const temporary = error instanceof ApiError && (error.status === 0 || error.status >= 500)
        if (!temporary || attempt === ATTEMPTS) throw error
        await new Promise((r) => setTimeout(r, 500 * 2 ** attempt))
      }
    }
  }
  async function worker() {
    for (let i = waiting.shift(); i !== undefined; i = waiting.shift()) {
      signal.throwIfAborted()
      await sendChunk(i)
      done++
      report()
    }
  }
  await Promise.all(Array.from({ length: PARALLEL }, worker))
  try {
    return await api.completeUpload(state.id)
  } finally {
    remember(file, null)
  }
}
