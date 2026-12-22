import type {
  Attachment, AuthConfig, BusHealth, CanChannel, Database, DecodedValue, EventList, EventQuery, Frame, Group, Measurement, Method,
  ProbeResult, SignalResult, StatisticsResult, StorageUsage, TraceFilter, UploadState, User,
} from './types'

const BASE = '/api/v1'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(BASE + path, init)
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error
    throw new ApiError(0, 'The server cannot be reached. Check your connection.')
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/auth/')) dispatchEvent(new Event('session-ended'))
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? body.detail : null
    throw new ApiError(response.status, detail ?? `The server reported an error (${response.status}).`)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

const send = <T>(method: string, path: string, body?: unknown, signal?: AbortSignal) =>
  request<T>(path, {
    method,
    signal,
    ...(body === undefined
      ? {}
      : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })

function traceParams(filter: TraceFilter, extra: Record<string, number> = {}): string {
  const p = new URLSearchParams()
  if (filter.channel !== null) p.set('channel', String(filter.channel))
  if (filter.direction) p.set('direction', filter.direction)
  if (filter.errorsOnly) p.set('errors_only', 'true')
  if (filter.search.trim()) p.set('search', filter.search.trim())
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v))
  return p.toString()
}

const m = (id: string) => `/measurements/${id}`

export const api = {
  authConfig: () => request<AuthConfig>('/auth/config'),
  me: () => request<{ user: User | null }>('/auth/me'),
  login: (id_token: string, nonce_secret: string) => send<{ user: User }>('POST', '/auth/login', { id_token, nonce_secret }),
  logout: () => send<void>('POST', '/auth/logout'),

  measurements: () => request<Measurement[]>('/measurements'),
  open: (id: string) => send<Measurement>('POST', `${m(id)}/open`),
  change: (id: string, patch: { keep?: boolean; shared?: boolean }) => send<Measurement>('PATCH', m(id), patch),
  remove: (id: string) => send<void>('DELETE', m(id)),
  cancel: (id: string) => send<Measurement>('POST', `${m(id)}/cancel`),
  retry: (id: string) => send<Measurement>('POST', `${m(id)}/retry`),
  usage: () => request<StorageUsage>('/storage/usage'),

  startUpload: (filename: string, size_bytes: number) =>
    send<UploadState>('POST', '/measurements/uploads', { filename, size_bytes }),
  uploadState: (id: string) => request<UploadState>(`/measurements/uploads/${id}`),
  completeUpload: (id: string) => send<Measurement>('POST', `/measurements/uploads/${id}/complete`),

  channels: (id: string) => request<Group[]>(`${m(id)}/channels`),
  retryGroup: (id: string, group: string) => send<void>('POST', `${m(id)}/groups/${group}/retry`),
  signals: (
    id: string,
    body: { signal_ids: string[]; start_ns: number | null; end_ns: number | null; max_points: number },
    signal?: AbortSignal,
  ) => send<{ duration_ns: number | null; signals: SignalResult[] }>('POST', `${m(id)}/signals/query`, body, signal),
  probes: (
    id: string,
    body: { signal_ids: string[]; p1_ns: number; p2_ns: number; method: Method },
    signal?: AbortSignal,
  ) => send<{ delta_ns: number; signals: ProbeResult[] }>('POST', `${m(id)}/probes`, body, signal),
  step: (id: string, signal_id: string, t_ns: number, forward: boolean) =>
    send<{ t_ns: number | null }>('POST', `${m(id)}/samples/step`, { signal_id, t_ns, forward }),
  statistics: (
    id: string,
    body: { signal_ids: string[]; start_ns: number; end_ns: number },
    signal?: AbortSignal,
  ) => send<{ signals: StatisticsResult[] }>('POST', `${m(id)}/statistics`, body, signal),

  events: (id: string, query: EventQuery, signal?: AbortSignal) =>
    send<EventList | { status: 'pending' }>('POST', `${m(id)}/events`, query, signal),
  busHealth: (id: string, retry = false) =>
    request<BusHealth | { status: 'pending' } | { status: 'failed'; error: string }>(`${m(id)}/bus-health${retry ? '?retry=true' : ''}`),

  frames: (id: string, filter: TraceFilter, offset: number, limit: number, signal?: AbortSignal) =>
    request<Frame[]>(`${m(id)}/frames?${traceParams(filter, { offset, limit })}`, { signal }),
  frameCount: (id: string, filter: TraceFilter, signal?: AbortSignal) =>
    request<{ count: number }>(`${m(id)}/frames/count?${traceParams(filter)}`, { signal }),
  seek: (id: string, filter: TraceFilter, t_ns: number) =>
    request<{ offset: number }>(`${m(id)}/frames/seek?${traceParams(filter, { t_ns })}`),
  frameSignals: (id: string, frame: number) =>
    request<DecodedValue[]>(`${m(id)}/frames/${frame}/signals`),

  databases: () => request<Database[]>('/databases'),
  uploadDatabase: (file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<Database>('/databases', { method: 'POST', body })
  },
  canChannels: (id: string) => request<CanChannel[]>(`${m(id)}/can-channels`),
  attachments: (id: string) => request<Attachment[]>(`${m(id)}/databases`),
  attach: (id: string, database_id: string, can_channel: number) =>
    send<Attachment>('POST', `${m(id)}/databases`, { database_id, can_channel }),
  detach: (id: string, attachment: string) =>
    send<void>('DELETE', `${m(id)}/databases/${attachment}`),
}
