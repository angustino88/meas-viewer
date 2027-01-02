import type {
  Aligned, CodeChange, CodeDifferenceLine, CodeFile, CodeFound, CodeLink, CodeName, CodeRepository, CodeToken, CodeVersion,
  Graph, GraphPoint, GraphRelated, KnowledgeConflict, TicketCase, TicketCases, AccessRequest, AiFoundList, AiWay, AllCosts, Bill, ModelPrice, PriceList, Prices, AiOwnUsage, AiState, Analysis, AnalysisInput, AnalysisRow, AnswerSteps, AskBack, KeptAnalysis, KeptList, KnowledgeEntry, KnowledgeHit, KnowledgeInput, KnowledgeOverview, KnowledgeSummary, KnowledgeText, Outcome, FitReason, KnownProblems, OpenQuestion, Skills, StandardInput, StandardQuestion, StatusChoices, StatusMeaning, StandardTest, StandardTestRow, Verdict, AiSignals, AiVehicle, Attachment, AuthConfig, Board, Bookmark, BulkAction, BulkResult, BusComparison, BusHealth, BusRule, By, CanChannel, Change, ChangeableMessage, Changes, CheckNames, Checks, ChecksumFit, ChecksumPlace, ChecksumTry, ComputedSignal, CounterRange, Database, DatabaseBus, DatabaseComparison, DatabaseFit, DatabaseValues, DatabaseMessage, DatabaseMessageRow, DecodedValue, DiagnosticMessage, Diagnostics, Draft, DraftInput, Duplicate, EventList, EventQuery, ExportRequest, FittingDatabases, Feedback, FeedbackChange, FeedbackNews, FeedbackRow, FixPart, NewFeedback,
  Frame, Group, HitList, HitQuery, Identifier, AccessTokens, TokenInput, KnownAlgorithm, Learned, LearnedSignal, LiveAnswer, LivePointer, LostSignal, PairsByHand, SimilarMessage, ComparisonReview, ComparedFiles, KeptComparison, ReviewedFiles, Match, MailReport, Notifications, Topic, RoleChange, Folder, FoundPerson, FramesExport, LinkAccess, Room, Meanings, Measurement, Member, Method, NamesFile, ProbeResult, Protected, SavedDisplay, SavedSearch, SearchCheck, SignalInfo, SignalLink, SignalResult, StatisticsResult, StorageUsage, TraceFilter, TraceSort,
  NamedSignal, NamesSource, Report, Trash, UploadState, UsedNames, User, VehicleData, VehicleOptions, VehicleSetup, WantedSignal, Workspace, XyData, Adjust, SurroundingsData, HistogramData, SpectrumData, TablePage, TableRows, Ticket, TicketIssue, VideoState, SkillDraft, WrongAnswer,
  OthersWorkspaces, MyTeam, Team, TeamAccess, TeamInput, TeamListed, TeamRole, TeamWaiting, ServerReport, AccessKey, NewAccessKey,
} from './types'

const BASE = '/api/v1'

export interface VehicleQuery { signals: Record<string, string>; adjust: Record<string, Adjust>; options: VehicleOptions; start_ns: number; end_ns: number }

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

const OFFLINE = 'The server cannot be reached. Check your connection.'

function errorFrom(status: number, path: string, body: unknown): ApiError {
  if (status === 401 && !path.startsWith('/auth/')) dispatchEvent(new Event('session-ended'))
  const detail = (body as { detail?: unknown } | null)?.detail
  return new ApiError(status, typeof detail === 'string' ? detail : `The server reported an error (${status}).`)
}

async function answer(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    response = await fetch(BASE + path, init)
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error
    throw new ApiError(0, OFFLINE)
  }
  if (!response.ok) throw errorFrom(response.status, path, await response.json().catch(() => null))
  return response
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await answer(path, init)
  return response.status === 204 ? (undefined as T) : response.json()
}

/** A file that the server makes for this request. */
async function fileFrom(path: string, body: { format: string }): Promise<{ name: string; blob: Blob }> {
  const response = await answer(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? `export.${body.format}`
  return { name, blob: await response.blob() }
}

const STALLED = 90_000 // ms without any progress

/** PUT of raw bytes. Not with fetch, because that does not tell how much has been sent. */
export function putBytes(path: string, body: Blob, headers: Record<string, string>, onProgress: (bytes: number) => void, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason)
    const xhr = new XMLHttpRequest()
    let timer = 0
    // A connection can die without any error, for example after the PC was asleep.
    const alive = () => { clearTimeout(timer); timer = window.setTimeout(() => xhr.abort(), STALLED) }
    const stop = () => xhr.abort()
    xhr.open('PUT', BASE + path)
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value)
    xhr.upload.onprogress = (e) => { alive(); onProgress(e.loaded) }
    xhr.onload = () => {
      if (xhr.status < 300) return resolve()
      let parsed: unknown = null
      try { parsed = JSON.parse(xhr.responseText) } catch { /* not from the API */ }
      reject(errorFrom(xhr.status, path, parsed))
    }
    xhr.onerror = () => reject(new ApiError(0, OFFLINE))
    xhr.onabort = () => reject(signal.aborted ? signal.reason : new ApiError(0, OFFLINE))
    xhr.onloadend = () => { clearTimeout(timer); signal.removeEventListener('abort', stop) }
    signal.addEventListener('abort', stop)
    alive()
    xhr.send(body)
  })
}

const send = <T>(method: string, path: string, body?: unknown, signal?: AbortSignal) =>
  request<T>(path, {
    method,
    signal,
    ...(body === undefined
      ? {}
      : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })

function sendWith<T>(path: string, body: unknown, pictures: File[]): Promise<T> {
  const form = new FormData()
  form.append('body', JSON.stringify(body))
  for (const x of pictures) form.append('pictures', x)
  return request<T>(path, { method: 'POST', body: form })
}

function traceParams(filter: TraceFilter, extra: Record<string, number | string> = {}, sort: TraceSort = null): string {
  const p = new URLSearchParams()
  if (filter.channel !== null) p.set('channel', String(filter.channel))
  if (filter.direction) p.set('direction', filter.direction)
  if (filter.errorsOnly) p.set('errors_only', 'true')
  if (filter.search.trim()) p.set('search', filter.search.trim())
  if (filter.messages?.keys.length) p.set(filter.messages.hide ? 'hide' : 'only', filter.messages.keys.join('.'))
  if (filter.data) p.set('data', filter.data)
  if (filter.changed) p.set('changed', filter.changed)
  if (sort) { p.set('sort', sort.by); p.set('descending', String(sort.down)) }
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v))
  return p.toString()
}

/** One bus of each of two files, as the API wants it. */
const both = (before: DatabaseBus, after: DatabaseBus) => new URLSearchParams({ before: before.id, before_cluster: before.cluster, after: after.id, after_cluster: after.cluster })
const m = (id: string) => `/measurements/${id}`
/** Without a workspace, the server takes the first one of the user. */
const at = (path: string, workspace: string | null) => (workspace ? `${path}?workspace=${workspace}` : path)
const plus = (path: string, also: string | null) => (also ? `${path}?also=${also}` : path)

export const api = {
  authConfig: () => request<AuthConfig>('/auth/config'),
  me: () => request<{ user: User }>('/auth/me'),
  login: (id_token: string, nonce_secret: string) => send<{ user: User }>('POST', '/auth/login', { id_token, nonce_secret }),
  logout: () => send<void>('POST', '/auth/logout'),

  settings: () => request<Record<string, unknown>>('/settings'),
  /** `keepalive` lets it arrive when the page is closed, up to 64 KB. */
  saveSetting: (key: string, value: unknown, keepalive = false) =>
    request<void>(`/settings/${key}`, { method: 'PUT', keepalive, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ value }) }),
  view: (id: string) => request<{ content: unknown }>(`${m(id)}/view`),
  saveView: (id: string, content: unknown, keepalive = false) =>
    request<void>(`${m(id)}/view`, { method: 'PUT', keepalive, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content }) }),

  /** Who looks at a recording together, see features/live. */
  live: (id: string) => request<string[]>(`${m(id)}/live`),
  joinLive: (room: Room, client: string, state: unknown) => send<LiveAnswer>('POST', `/${room}/live`, { client, state }),
  syncLive: (room: Room, body: { client: string; known: number; state?: unknown; following: boolean; pointer: LivePointer | null; mark: LivePointer | null }) => send<LiveAnswer>('POST', `/${room}/live/sync`, body),
  /** Takes control when nobody has it. Otherwise it asks the one who has it. */
  leadLive: (room: Room, client: string, state: unknown) => send<LiveAnswer>('POST', `/${room}/live/lead`, { client, state }),
  stopAskingLive: (room: Room, client: string) => send<LiveAnswer>('POST', `/${room}/live/lead/cancel`, { client }),
  answerLive: (room: Room, client: string, to: string, give: boolean) => send<LiveAnswer>('POST', `/${room}/live/answer`, { client, to, give }),
  callLive: (room: Room, client: string) => send<LiveAnswer>('POST', `/${room}/live/call`, { client }),
  /** `keepalive` lets it arrive when the page is closed. */
  leaveLive: (room: Room, client: string) => request<void>(`/${room}/live/${client}`, { method: 'DELETE', keepalive: true }),

  report: (days: number) => request<Report>(`/admin/report?days=${days}`),
  makeAdmin: (user: string, admin: boolean) => send<void>('PUT', `/admin/people/${user}/admin`, { admin }),
  roleChanges: () => request<RoleChange[]>('/admin/role-changes'),
  newTeams: () => request<TeamWaiting[]>('/admin/team-requests'),
  answerNewTeam: (id: string, approve: boolean, answer: string) => send<void>('PUT', `/admin/team-requests/${id}`, { approve, answer }),
  setTeamQuota: (id: string, quota_bytes: number) => send<void>('PUT', `/admin/teams/${id}/quota`, { quota_bytes }),

  prices: () => request<Prices>('/prices'),
  /** From the next month on */
  setPrices: (body: PriceList) => send<Prices>('PUT', '/admin/prices', body),
  dropPrices: () => send<Prices>('DELETE', '/admin/prices'),
  setModelPrice: (body: ModelPrice) => send<Prices>('PUT', '/admin/prices/models', body),
  dropModelPrice: (model: string) => send<Prices>('DELETE', `/admin/prices/models?${new URLSearchParams({ model })}`),
  costs: () => request<AllCosts>('/admin/costs'),
  billsOf: (month: string) => request<Bill[]>(`/admin/bills?month=${month}`),
  chargeBills: (month: string) => send<void>('POST', '/admin/bills/charge', { month }),
  correctBill: (id: string, text: string, amount: number) => send<void>('POST', `/admin/bills/${id}/corrections`, { text, amount }),
  /** With an amount, the bill also gets a correction. */
  answerObjection: (id: string, answer: string, text: string, amount: number) => send<void>('PUT', `/admin/bills/${id}/answer`, { answer, text, amount }),
  offerService: (team: string, body: { text: string; amount: number; feedback: number | null }) => send<{ id: string }>('POST', `/admin/teams/${team}/services`, body),
  withdrawService: (team: string, id: string) => send<void>('DELETE', `/admin/teams/${team}/services/${id}`),

  teams: () => request<TeamListed[]>('/teams'),
  myTeam: () => request<MyTeam>('/teams/mine'),
  askToJoin: (team_id: string, reason: string) => send<MyTeam>('POST', '/teams/requests/join', { team_id, reason }),
  /** An administrator has the team at once. */
  askForTeam: (team: TeamInput) => send<MyTeam>('POST', '/teams/requests/new', team),
  withdrawRequest: () => send<MyTeam>('DELETE', '/teams/requests'),
  seenAnswer: () => send<void>('PUT', '/teams/requests/seen'),
  team: (id: string) => request<Team>(`/teams/${id}`),
  changeTeam: (id: string, team: TeamInput) => send<void>('PUT', `/teams/${id}`, team),
  closeTeam: (id: string) => send<void>('DELETE', `/teams/${id}`),
  answerRequest: (team: string, id: string, approve: boolean, answer: string) => send<void>('PUT', `/teams/${team}/requests/${id}`, { approve, answer }),
  /** An empty token keeps the one of before. */
  setTeamAi: (team: string, body: { way: AiWay; provider?: string; token?: string; model?: string }) => send<void>('PUT', `/teams/${team}/ai`, body),
  setTeamLimits: (team: string, most: number | null, most_ai: number | null) => send<void>('PUT', `/teams/${team}/limits`, { most, most_ai }),
  answerService: (team: string, id: string, approve: boolean, answer: string) => send<void>('PUT', `/teams/${team}/services/${id}`, { approve, answer }),
  objectTo: (team: string, bill: string, text: string) => send<void>('POST', `/teams/${team}/bills/${bill}/objections`, { text }),
  addToTeam: (team: string, username: string) => send<void>('POST', `/teams/${team}/people`, { username }),
  setTeamRole: (team: string, user: string, role: TeamRole) => send<void>('PUT', `/teams/${team}/people/${user}/role`, { role }),
  /** Also to leave it. */
  removeFromTeam: (team: string, user: string) => send<void>('DELETE', `/teams/${team}/people/${user}`),
  setProxy: (team: string, manager: string, proxy: { user_id: string; first_day: string; last_day: string | null }) => send<void>('PUT', `/teams/${team}/people/${manager}/proxy`, proxy),
  endProxy: (team: string, manager: string) => send<void>('DELETE', `/teams/${team}/people/${manager}/proxy`),

  notifications: () => request<Notifications>('/notifications'),
  /** null: all of them */
  readNotifications: (ids: string[] | null) => send<void>('PUT', '/notifications/read', { ids }),
  chooseMail: (topic: Topic, wanted: boolean) => send<void>('PUT', '/notifications/mail', { topic, wanted }),
  mailReport: () => request<MailReport>('/admin/mail'),
  serverState: () => request<ServerReport>('/admin/server'),
  testMail: () => send<void>('POST', '/admin/mail/test'),
  feedbackBoard: () => request<Board>('/admin/feedback'),
  changeFeedback: (id: string, change: FeedbackChange) => send<void>('PATCH', `/admin/feedback/${id}`, change),
  feedbackNews: () => request<FeedbackNews>('/feedback/news'),
  ownFeedback: () => request<FeedbackRow[]>('/feedback'),
  feedback: (number: number) => request<Feedback>(`/feedback/${number}`),
  sendFeedback: (body: NewFeedback, pictures: File[]) => sendWith<Feedback>('/feedback', body, pictures),
  answerFeedback: (id: string, text: string, pictures: File[]) => sendWith<Feedback>(`/feedback/${id}/comments`, { text }, pictures),
  feedbackPicture: (id: string, picture: string) => `${BASE}/feedback/${id}/pictures/${picture}`,
  seenFeedback: (id: string) => send<void>('PUT', `/feedback/${id}/seen`),
  removeFeedback: (id: string) => send<void>('DELETE', `/feedback/${id}`),
  othersWorkspaces: (text: string) => request<OthersWorkspaces>(`/admin/workspaces?q=${encodeURIComponent(text)}`),
  giveToTeam: (id: string, team_id: string) => send<{ id: string; name: string; owner: string }>('PUT', `/admin/workspaces/${id}/team`, { team_id }),

  /** `also` is a workspace of somebody else, which only administrators get. */
  workspaces: (also: string | null) => request<Workspace[]>(plus('/workspaces', also)),
  createWorkspace: (name: string, team_access: TeamAccess) => send<Workspace>('POST', '/workspaces', { name, team_access }),
  setTeamAccess: (id: string, access: TeamAccess) => send<Workspace>('PUT', `/workspaces/${id}/team-access`, { access }),
  renameWorkspace: (id: string, name: string) => send<Workspace>('PATCH', `/workspaces/${id}`, { name }),
  removeWorkspace: (id: string) => send<void>('DELETE', `/workspaces/${id}`),
  members: (id: string) => request<Member[]>(`/workspaces/${id}/members`),
  shareWorkspace: (id: string, username: string, can_edit: boolean) => send<Member[]>('PUT', `/workspaces/${id}/members`, { username, can_edit }),
  removeMember: (id: string, user: string) => send<void>('DELETE', `/workspaces/${id}/members/${user}`),
  setLink: (id: string, access: LinkAccess) => send<Workspace>('PUT', `/workspaces/${id}/link`, { access }),
  accessKeys: (id: string) => request<AccessKey[]>(`/workspaces/${id}/keys`),
  makeAccessKey: (id: string, name: string, days: number) => send<NewAccessKey>('POST', `/workspaces/${id}/keys`, { name, days }),
  removeAccessKey: (id: string, key: string) => send<void>('DELETE', `/workspaces/${id}/keys/${key}`),
  joinWorkspace: (id: string, key: string) => send<Workspace>('POST', `/workspaces/${id}/join`, { key }),
  seenWorkspace: (id: string) => send<void>('PUT', `/workspaces/${id}/seen`),
  people: (q: string) => request<FoundPerson[]>(`/people?${new URLSearchParams({ q })}`),
  /** The answer never says whether there is something to ask for. */
  askForAccess: (to: { workspace_id: string } | { measurement_id: string }) => send<void>('POST', '/access-requests', to),
  accessRequests: () => request<AccessRequest[]>('/access-requests'),
  refuseAccess: (id: string, user: string) => send<void>('DELETE', `/workspaces/${id}/requests/${user}`),

  folders: (workspace: string) => request<Folder[]>(at('/folders', workspace)),
  createFolder: (workspace: string, folder: Omit<Folder, 'id'>) => send<Folder>('POST', at('/folders', workspace), folder),
  changeFolder: ({ id, ...folder }: Folder) => send<Folder>('PATCH', `/folders/${id}`, folder),
  removeFolder: (id: string) => send<void>('DELETE', `/folders/${id}`),

  measurements: (also: string | null) => request<Measurement[]>(plus('/measurements', also)),
  open: (id: string) => send<Measurement>('POST', `${m(id)}/open`),
  change: (id: string, patch: { keep?: boolean; shared?: boolean; workspace_id?: string; folder_id?: string; name?: string }) => send<Measurement>('PATCH', m(id), patch),
  remove: (id: string) => send<void>('DELETE', m(id)),
  bulk: (ids: string[], action: BulkAction, to: { workspace_id?: string; folder_id?: string } = {}) => send<BulkResult>('POST', '/measurements/bulk', { ids, action, ...to }),
  trash: (also: string | null) => request<Trash>(plus('/trash', also)),
  restoreWorkspace: (id: string) => send<void>('POST', `/trash/workspaces/${id}/restore`),
  purgeWorkspace: (id: string) => send<void>('DELETE', `/trash/workspaces/${id}`),
  cancel: (id: string) => send<Measurement>('POST', `${m(id)}/cancel`),
  retry: (id: string) => send<Measurement>('POST', `${m(id)}/retry`),
  usage: () => request<StorageUsage>('/storage/usage'),

  startUpload: (body: { filename: string; size_bytes: number; fingerprint: string | null; allow_duplicate: boolean; workspace_id: string; folder_id: string | null; video_of: string | null }) =>
    send<UploadState | Duplicate>('POST', '/measurements/uploads', body),
  uploadState: (id: string) => request<UploadState>(`/measurements/uploads/${id}`),
  completeUpload: (id: string) => send<Measurement>('POST', `/measurements/uploads/${id}/complete`),

  channels: (id: string) => request<Group[]>(`${m(id)}/channels`),
  retryGroup: (id: string, group: string) => send<void>('POST', `${m(id)}/groups/${group}/retry`),
  signals: (
    id: string,
    body: { signal_ids: string[]; start_ns: number | null; end_ns: number | null; max_points: number },
    signal?: AbortSignal,
  ) => send<{ duration_ns: number | null; signals: SignalResult[] }>('POST', `${m(id)}/signals/query`, body, signal),
  begin: (id: string) => request<{ status: 'ready' | 'pending'; begin_ns: number | null }>(`${m(id)}/begin`),
  align: (id: string, other_id: string, pairs: [string, string][]) => send<{ status: 'pending' } | Aligned>('POST', `${m(id)}/alignment`, { other_id, pairs }),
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

  xy: (id: string, body: { x_id: string; y_id: string; start_ns: number; end_ns: number }, signal?: AbortSignal) =>
    send<XyData | { status: 'pending' }>('POST', `${m(id)}/signals/xy`, body, signal),
  histogram: (id: string, signal: string, body: { start_ns: number; end_ns: number; bars: number }, abort?: AbortSignal) =>
    send<HistogramData | { status: 'pending' }>('POST', `${m(id)}/signals/${signal}/histogram`, body, abort),
  spectrum: (id: string, signal: string, body: { start_ns: number; end_ns: number; smooth: boolean; low_hz?: number; high_hz?: number }, abort?: AbortSignal) =>
    send<SpectrumData | { status: 'pending' }>('POST', `${m(id)}/signals/${signal}/spectrum`, body, abort),
  table: (id: string, body: TableRows & { signal_ids: string[]; offset: number; limit: number }, abort?: AbortSignal) =>
    send<TablePage | { status: 'pending' }>('POST', `${m(id)}/signals/table`, body, abort),
  tableSeek: (id: string, body: TableRows & { t_ns: number }) => send<{ status: 'ready'; offset: number } | { status: 'pending' }>('POST', `${m(id)}/signals/table/seek`, body),
  /** The car in 3D, if an administrator has put a file with one on the server. */
  carModel: async (progress?: (part: number) => void): Promise<ArrayBuffer | null> => {
    const response = await answer('/car-model')
    if (response.status === 204) return null
    const total = Number(response.headers.get('Content-Length'))
    const [reader, pieces] = [response.body!.getReader(), [] as Uint8Array<ArrayBuffer>[]]
    for (let got = 0; ;) {
      const { done, value } = await reader.read()
      if (done) return new Blob(pieces).arrayBuffer()
      pieces.push(value)
      got += value.length
      if (total) progress?.(Math.min(got / total, 1))
    }
  },
  vehicle: (id: string, body: VehicleQuery, signal?: AbortSignal) => send<VehicleData | { status: 'pending' }>('POST', `${m(id)}/vehicle`, body, signal),
  surroundings: (id: string, body: VehicleQuery, signal?: AbortSignal) => send<SurroundingsData | { status: 'pending' }>('POST', `${m(id)}/surroundings`, body, signal),
  meanings: (id: string, body: { input: string; ids: string[]; values: Record<string, string>; unit: string; signals: Record<string, string>; adjust: Record<string, Adjust> }, signal?: AbortSignal) =>
    send<Meanings | { status: 'pending' }>('POST', `${m(id)}/meanings`, body, signal),
  vehicleSetup: (id: string, suggest = false) => request<VehicleSetup>(`${m(id)}/vehicle-setup${suggest ? '?suggest=true' : ''}`),
  saveVehicleSetup: (body: { signals: Record<string, NamedSignal>; options: VehicleOptions; measurement_id: string; offered: Record<string, NamedSignal & { by: By }> }) => send<void>('PUT', '/vehicle-setup', body),
  saveComputed: (id: string, signal: ComputedSignal, signalId?: string) =>
    send<SignalInfo>(signalId ? 'PUT' : 'POST', `${m(id)}/computed${signalId ? `/${signalId}` : ''}`, signal),
  counterRange: (id: string, signalId: string) => request<CounterRange | { status: 'pending' }>(`${m(id)}/signals/${signalId}/counter`),
  removeComputed: (id: string, signalId: string) => send<void>('DELETE', `${m(id)}/computed/${signalId}`),
  /** The address of the uploaded file. One byte is asked for first, because a link cannot say why it does not work. */
  original: async (id: string) => {
    await answer(`${m(id)}/original`, { headers: { Range: 'bytes=0-0' } })
    return `${BASE}${m(id)}/original`
  },
  measurement: (id: string) => request<Measurement>(m(id)),
  /** A new recording with changes. This one stays as it is. */
  makeChanged: (id: string, body: { name: string; format: 'blf' | 'asc'; repair: boolean; changes: Change[]; zone_minutes: number }) => send<Measurement>('POST', `${m(id)}/changes`, body),
  changes: (id: string) => request<Changes>(`${m(id)}/changes`),
  changeable: (id: string, { channel, can_id, extended }: Pick<Identifier, 'channel' | 'can_id' | 'extended'>) =>
    request<ChangeableMessage>(`${m(id)}/changes/message?${new URLSearchParams({ channel: String(channel), can_id: String(can_id), extended: String(extended) })}`),
  exportSignals: (id: string, body: ExportRequest) => fileFrom(`${m(id)}/export`, body),

  video: (id: string) => request<VideoState>(`${m(id)}/video`),
  videoFile: (id: string, video: string) => `${BASE}${m(id)}/video/${video}`,
  moveVideo: (id: string, start_ns: number) => send<VideoState>('PATCH', `${m(id)}/video`, { start_ns }),
  takeVideo: (id: string, video_id: string) => send<VideoState>('POST', `${m(id)}/video`, { video_id }),
  removeVideo: (id: string) => send<void>('DELETE', `${m(id)}/video`),

  bookmarks: (id: string) => request<Bookmark[]>(`${m(id)}/bookmarks`),
  saveBookmark: (id: string, body: { start_ns: number; end_ns: number; text: string }, bookmark?: string) =>
    send<Bookmark>(bookmark ? 'PUT' : 'POST', `${m(id)}/bookmarks${bookmark ? `/${bookmark}` : ''}`, body),
  removeBookmark: (id: string, bookmark: string) => send<void>('DELETE', `${m(id)}/bookmarks/${bookmark}`),

  displays: (workspace: string | null) => request<SavedDisplay[]>(at('/displays', workspace)),
  saveDisplay: (workspace: string | null, name: string, content: unknown) => send<SavedDisplay>('PUT', at('/displays', workspace), { name, content }),
  removeDisplay: (id: string) => send<void>('DELETE', `/displays/${id}`),
  setStandard: (id: string, standard: boolean) => send<SavedDisplay>('PUT', `/displays/${id}/standard`, { standard }),

  checks: (workspace: string) => request<Checks>(at('/checks', workspace)),
  setBusRule: (workspace: string, rule: BusRule) => send<Checks>('PUT', at('/checks/bus', workspace), rule),
  saveCheck: (workspace: string, check: SearchCheck) => send<Checks>('PUT', at('/checks', workspace), check),
  removeCheck: (id: string) => send<void>('DELETE', `/checks/${id}`),
  runChecks: (workspace: string) => send<Checks>('POST', at('/checks/run', workspace)),

  events: (id: string, query: EventQuery, signal?: AbortSignal) =>
    send<EventList | { status: 'pending' }>('POST', `${m(id)}/events`, query, signal),
  match: (id: string, signals: WantedSignal[], signal?: AbortSignal) =>
    send<{ status: 'ready'; signals: Match[] } | { status: 'pending' }>('POST', `${m(id)}/match`, { signals }, signal),
  ai: () => request<AiState>('/ai'),
  aiUsage: (days: number) => request<AiOwnUsage>(`/ai/usage?days=${days}`),
  saveAiToken: (body: { token: string; model: string; provider: string }) => send<AiState>('PUT', '/ai/token', body),
  useAiToken: (used: boolean) => send<AiState>('PUT', '/ai/token/used', { used }),
  /** More of the token of Meadas in this month */
  askForMoreAi: (amount: number, reason: string) => send<AiState>('POST', '/ai/requests', { amount, reason }),
  withdrawMoreAi: () => send<AiState>('DELETE', '/ai/requests'),
  /** Returns the page of GitHub, which leads back to /github. */
  beginGithub: (model: string) => send<{ page: string }>('POST', '/ai/copilot', { model }),
  finishGithub: (code: string, state: string) => send<AiState>('POST', '/ai/copilot/finish', { code, state }),
  removeAiToken: () => send<void>('DELETE', '/ai/token'),
  jira: () => request<{ available: boolean }>('/jira'),
  accessTokens: () => request<AccessTokens>('/tokens'),
  saveAccessToken: (body: TokenInput) => send<AccessTokens>('PUT', '/tokens', body),
  removeAccessToken: (service: string, address: string) => send<void>('DELETE', `/tokens?${new URLSearchParams({ service, address })}`),
  tickets: (tickets: string[]) => send<Ticket[]>('POST', '/jira/tickets', { tickets }),
  ticketIssues: (tickets: string[]) => send<TicketIssue[]>('POST', '/jira/issues', { tickets }),
  aiSignals: (id: string, signals: WantedSignal[], where: string) => send<AiSignals>('POST', `${m(id)}/ai/signals`, { signals, where }),
  aiFind: (id: string, text: string, where: string) => send<AiFoundList>('POST', `${m(id)}/ai/find`, { text, where }),
  aiVehicle: (id: string, part: 'car' | 'around', signals: Record<string, string>, where: string) => send<AiVehicle>('POST', `${m(id)}/ai/vehicle`, { part, signals, where }),
  hits: (id: string, query: HitQuery, signal?: AbortSignal) =>
    send<HitList | { status: 'pending' }>('POST', `${m(id)}/hits`, query, signal),
  analyses: (id: string) => request<AnalysisRow[]>(`${m(id)}/ai/analyses`),
  analysis: (id: string, analysis: string) => request<Analysis>(`${m(id)}/ai/analyses/${analysis}`),
  startAnalysis: (id: string, body: AnalysisInput) => send<Analysis>('POST', `${m(id)}/ai/analyses`, body),
  /** One step, which takes as long as the AI thinks. `wait`: a moment before the next one. */
  nextStep: (id: string, analysis: string) => send<Analysis & { wait: boolean }>('POST', `${m(id)}/ai/analyses/${analysis}/next`),
  stopAnalysis: (id: string, analysis: string) => send<Analysis>('POST', `${m(id)}/ai/analyses/${analysis}/stop`),
  continueAnalysis: (id: string, analysis: string) => send<Analysis>('POST', `${m(id)}/ai/analyses/${analysis}/continue`),
  /** To what the assistant has asked back. null as an answer: not known, no answers: go on without */
  answerAnalysis: (id: string, analysis: string, body: { step: string; answers: (string | null)[] | null }) => send<Analysis>('POST', `${m(id)}/ai/analyses/${analysis}/answers`, body),
  removeAnalysis: (id: string, analysis: string, conversation = false) => send<void>('DELETE', `${m(id)}/ai/analyses/${analysis}${conversation ? '?conversation=true' : ''}`),
  ruleOut: (id: string, analysis: string, cause: number, body: { ruled_out: boolean; note?: string }) => send<Analysis>('PUT', `${m(id)}/ai/analyses/${analysis}/causes/${cause}`, body),
  settle: (id: string, analysis: string, settled: boolean) => send<Analysis>('PUT', `${m(id)}/ai/analyses/${analysis}/settled`, { settled }),
  archive: (workspace: string, text: string, outcome: Outcome | null) => request<KeptList>(`/kept-analyses?${new URLSearchParams({ workspace, text, ...(outcome && { outcome }) })}`),
  archived: (analysis: string) => request<KeptAnalysis>(`/kept-analyses/${analysis}`),
  changeArchived: (analysis: string, body: { outdated?: boolean; settled?: boolean }) => send<KeptAnalysis>('PATCH', `/kept-analyses/${analysis}`, body),
  removeArchived: (analysis: string) => send<void>('DELETE', `/kept-analyses/${analysis}`),
  standard: (workspace: string) => request<{ questions: StandardQuestion[]; tests: StandardTestRow[] }>(at('/ai/standard', workspace)),
  saveStandard: (workspace: string, body: StandardInput, id?: string) => send<StandardQuestion>(id ? 'PUT' : 'POST', at(`/ai/standard/questions${id ? `/${id}` : ''}`, workspace), body),
  removeStandard: (workspace: string, id: string) => send<void>('DELETE', at(`/ai/standard/questions/${id}`, workspace)),
  startTest: (workspace: string, body: { note: string; where: string }) => send<StandardTest>('POST', at('/ai/standard/tests', workspace), body),
  test: (workspace: string, id: string) => request<StandardTest>(at(`/ai/standard/tests/${id}`, workspace)),
  nextOfTest: (workspace: string, id: string) => send<StandardTest & { wait: boolean }>('POST', at(`/ai/standard/tests/${id}/next`, workspace)),
  afterProblem: (workspace: string, id: string, what: 'again' | 'skip') => send<StandardTest>('POST', at(`/ai/standard/tests/${id}/${what}`, workspace)),
  correctAnswer: (workspace: string, id: string, answer: string, verdict: Verdict) => send<StandardTest>('PUT', at(`/ai/standard/tests/${id}/answers/${answer}`, workspace), { verdict }),
  removeTest: (workspace: string, id: string) => send<void>('DELETE', at(`/ai/standard/tests/${id}`, workspace)),
  knowledgeOverview: (workspace: string) => request<KnowledgeOverview>(at('/knowledge/overview', workspace)),
  /** How entries and answers are connected, and which entries contradict each other */
  graph: (workspace: string, text: string, kind: string | null) => request<Graph>(`/graph?${new URLSearchParams({ workspace, text, ...(kind && { kind }) })}`),
  graphPoint: (workspace: string, kind: string, key: string) => request<GraphPoint>(`/graph/thing?${new URLSearchParams({ workspace, kind, key })}`),
  graphRelated: (workspace: string, source: string) => request<GraphRelated[]>(at(`/graph/related/${source}`, workspace)),
  conflicts: (workspace: string, entry?: string) => request<KnowledgeConflict[]>(at('/graph/conflicts', workspace) + (entry ? `&entry=${entry}` : '')),
  compareAll: (workspace: string) => send<number>('POST', at('/graph/conflicts/compare', workspace)),
  decideConflict: (workspace: string, conflict: string, note: string | null) => send<void>('PUT', at(`/graph/conflicts/${conflict}`, workspace), { note }),
  openQuestions: (workspace: string) => request<OpenQuestion[]>(at('/knowledge/questions', workspace)),
  closeQuestion: (workspace: string, analysis: string) => send<void>('POST', at(`/knowledge/questions/${analysis}/close`, workspace)),
  /** All steps of the conversation of an answer, also when its recording was deleted. */
  answerSteps: (workspace: string, analysis: string, cause: number | null) => request<AnswerSteps>(at(`/knowledge/answers/${analysis}/steps`, workspace) + (cause === null ? '' : `&cause=${cause}`)),
  confirmAnswer: (workspace: string, analysis: string, body: { cause_number: number | null; said: string }) => send<KnowledgeEntry>('POST', at(`/knowledge/answers/${analysis}/confirm`, workspace), body),
  decideLesson: (workspace: string, analysis: string, number: number, keep: boolean | null) => send<{ answer: 'kept' | 'no' | null; entry: string | null }>('PUT', at(`/knowledge/answers/${analysis}/lessons/${number}`, workspace), { keep }),
  askBack: () => request<AskBack | null>('/knowledge/ask-back'),
  askLater: (workspace: string, analysis: string, never: boolean) => send<void>('POST', at(`/knowledge/answers/${analysis}/later`, workspace), { never }),
  /** The AI reads the whole conversation, which takes a while. */
  draftKnowledge: (workspace: string, analysis: string, body: DraftInput) => send<Draft>('POST', at(`/knowledge/answers/${analysis}/draft`, workspace), body),
  howItFits: (measurement: string, entry: string) => request<FitReason[]>(`/knowledge/found/${measurement}/${encodeURIComponent(entry)}`),
  knownProblems: (measurement: string) => request<KnownProblems>(`/knowledge/found/${measurement}`),
  knowledge: (workspace: string) => request<KnowledgeEntry[]>(at('/knowledge', workspace)),
  searchKnowledge: (workspace: string, text: string, tags: string[], domain: string | null) => request<KnowledgeHit[]>(`/knowledge/search?${new URLSearchParams([['workspace', workspace], ['text', text], ...tags.map((x) => ['tag', x]), ...(domain ? [['domain', domain]] : [])])}`),
  knowledgeSummary: (workspace: string) => request<KnowledgeSummary>(at('/knowledge/summary', workspace)),
  /** `was`: how it was called until now. Its entries go with it */
  changeDomains: (workspace: string, domains: { name: string; was: string | null }[]) => send<void>('PUT', at('/knowledge/domains', workspace), { domains }),
  /** What the AI would choose for each of these entries. Nothing is saved */
  proposeDomains: (workspace: string, ids: string[]) => send<Record<string, string>>('POST', at('/knowledge/domains/propose', workspace), { ids }),
  /** Cases that the AI proposes from the tickets of an export */
  ticketCases: (entry: string) => request<TicketCases>(`/knowledge/${entry}/cases`),
  /** The AI reads the next problem. null: there is no more */
  findCase: (entry: string, code: boolean) => send<TicketCase | null>('POST', `/knowledge/${entry}/cases?code=${code}`),
  /** It reads a problem again, with the changes of the source code */
  readChanges: (entry: string, group: string) => send<TicketCase>('POST', `/knowledge/${entry}/cases/${group}/changes`),
  decideCase: (entry: string, group: string, keep: boolean | null) => send<{ case_id: string | null }>('PUT', `/knowledge/${entry}/cases/${group}`, { keep }),
  /** The code of the fix of a case, only for who can edit the workspace */
  readFix: (entry: string) => request<FixPart[]>(`/knowledge/${entry}/fix`),
  readKnowledge: (entry: string) => request<KnowledgeText>(`/knowledge/${entry}`),
  /** Which columns of a file with requirements can be their status, with all values */
  requirementStatus: (entry: string) => request<StatusChoices>(`/knowledge/${entry}/status`),
  /** For all files with the same columns. Returns how many others these are */
  chooseStatus: (entry: string, body: { column: string | null; values: Record<string, StatusMeaning> }) => send<{ others: number }>('PUT', `/knowledge/${entry}/status`, body),
  /** Rules and terms that say nearly the same as a new one, or the opposite. `without`: the entry that is changed */
  similarEntries: (workspace: string, body: { title: string; text: string; without?: string }) => send<KnowledgeEntry[]>('POST', at('/knowledge/similar', workspace), body),
  /** Which of these files, by their SHA-256, are there already */
  knownDocuments: (workspace: string, checksums: string[]) => send<string[]>('POST', at('/knowledge/known', workspace), { checksums }),
  addDocument: (workspace: string, file: File, tags: string[], domain: string | null, signal: AbortSignal) => {
    const body = new FormData()
    body.append('file', file)
    for (const x of tags) body.append('tag', x)
    if (domain) body.append('domain', domain)
    return request<KnowledgeEntry & { new: boolean }>(at('/knowledge/documents', workspace), { method: 'POST', body, signal })
  },
  saveKnowledge: (workspace: string, body: KnowledgeInput, entry?: string) => send<KnowledgeEntry>(entry ? 'PUT' : 'POST', entry ? `/knowledge/${entry}` : at('/knowledge', workspace), body),
  describeDocument: (entry: string, body: { title: string; tags: string[]; domain?: string | null; outdated: boolean; start_here: boolean }) => send<KnowledgeEntry>('PUT', `/knowledge/${entry}/about`, body),
  markKnowledge: (workspace: string, body: { ids: string[]; add?: string[]; remove?: string[]; domain?: string; outdated?: boolean; read?: boolean; draft?: boolean }) => send<void>('POST', at('/knowledge/marks', workspace), body),
  /** Methods of the assistant: those that come with Meadas, and the own ones, which are entries of the knowledge */
  skills: (workspace: string) => request<Skills>(at('/skills', workspace)),
  switchSkill: (workspace: string, name: string, on: boolean) => send<void>('PUT', at(`/skills/${name}`, workspace), { on }),
  wrongAnswers: (workspace: string) => request<WrongAnswer[]>(at('/skills/wrong-answers', workspace)),
  draftSkill: (workspace: string, answers: string[]) => send<SkillDraft>('POST', at('/skills/draft', workspace), { answers }),
  skillFile: (workspace: string, id: string) => request<{ name: string; text: string }>(at(`/skills/${id}/file`, workspace)),
  addSkill: (workspace: string, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<KnowledgeEntry>(at('/knowledge/skills', workspace), { method: 'POST', body })
  },
  removeEntries: (workspace: string, ids: string[]) => send<void>('POST', at('/knowledge/remove', workspace), { ids }),
  code: (workspace: string) => request<CodeVersion[]>(at('/code', workspace)),
  codeElsewhere: (workspace: string) => request<CodeVersion[]>(at('/code/elsewhere', workspace)),
  beginCode: (workspace: string, body: { project: string; version: string }) => send<CodeVersion>('POST', at('/code', workspace), body),
  /** Some files with their paths, or one ZIP file */
  sendCode: (id: string, files: { path: string; file: File }[], signal: AbortSignal) => {
    const body = new FormData()
    for (const { path, file } of files) body.append('files', file, path)
    return request<void>(`/code/${id}/files`, { method: 'POST', body, signal })
  },
  codeHosts: () => request<{ hosts: string[] }>('/code/repository'),
  codeFolders: (workspace: string, body: { address: string; ref: string; token: string; tokens?: CodeToken[] }, signal: AbortSignal) => send<CodeRepository>('POST', at('/code/repository/folders', workspace), body, signal),
  /** Some files of a repository, instead of files from this computer. Their paths begin at the folder `top` */
  loadCode: (id: string, body: { address: string; commit: string; files: string[]; top: string; token: string; tokens: CodeToken[] }, signal: AbortSignal) => send<void>('POST', `/code/${id}/repository`, body, signal),
  finishCode: (id: string, signal: AbortSignal) => send<CodeVersion>('POST', `/code/${id}/finish`, undefined, signal),
  /** The project gets the new name in all of its versions */
  renameCode: (id: string, body: { project: string; version: string }) => send<CodeVersion>('PUT', `/code/${id}/name`, body),
  removeCode: (id: string) => send<void>('DELETE', `/code/${id}`),
  codePaths: (id: string) => request<string[]>(`/code/${id}/paths`),
  searchCode: (id: string, text: string) => request<CodeFound>(`/code/${id}/search?${new URLSearchParams({ text })}`),
  codeFile: (id: string, path: string) => request<CodeFile>(`/code/${id}/file?${new URLSearchParams({ path })}`),
  shareCode: (id: string, workspace: string) => request<void>(`/code/${id}/shares/${workspace}`, { method: 'PUT' }),
  unshareCode: (id: string, workspace: string) => request<void>(`/code/${id}/shares/${workspace}`, { method: 'DELETE' }),
  codeChanges: (id: string, before: string) => request<{ changes: CodeChange[]; more: number }>(`/code/${id}/changes?${new URLSearchParams({ before })}`),
  codeDifference: (id: string, before: string, { path, line, old_path, old_line }: CodeChange, whole: boolean) =>
    request<CodeDifferenceLine[]>(`/code/${id}/difference?${new URLSearchParams({ before, path, line: `${line}`, old_path, old_line: `${old_line}`, whole: `${whole}` })}`),
  codeLinks: (id: string, recording: string) => request<CodeLink[]>(`/code/${id}/links?${new URLSearchParams({ measurement_id: recording })}`),
  linkCode: (id: string, link: { name: string; path: string; signal_name: string; group: string }) => send<void>('PUT', `/code/${id}/links`, link),
  unlinkCode: (id: string, link: string) => request<void>(`/code/${id}/links/${link}`, { method: 'DELETE' }),
  codeName: (id: string, name: string, path: string, line: number) => request<CodeName>(`/code/${id}/name?${new URLSearchParams({ name, path, line: String(line) })}`),
  removeKnowledge: (entry: string) => send<void>('DELETE', `/knowledge/${entry}`),
  learned: (workspace: string) => request<Learned[]>(`/learned?workspace=${workspace}`),
  importLearned: (workspace: string, signals: (LearnedSignal & { right: boolean })[]) => send<void>('POST', `/learned?workspace=${workspace}`, { signals }),
  forgetLearned: (workspace: string, key: string, mine: boolean) => send<void>('DELETE', `/learned/${key}?workspace=${workspace}&mine=${mine}`),
  signalLinks: () => request<SignalLink[]>('/signal-links'),
  saveSignalLink: (link: Omit<SignalLink, 'id'> & { measurement_id: string; unit: string; by: By | null }) => send<SignalLink>('PUT', '/signal-links', link),
  removeSignalLink: (id: string) => send<void>('DELETE', `/signal-links/${id}`),
  searches: () => request<SavedSearch[]>('/searches'),
  search: (id: string) => request<SavedSearch & { content: unknown }>(`/searches/${id}`),
  saveSearch: (name: string, content: unknown) => send<SavedSearch>('PUT', '/searches', { name, content }),
  removeSearch: (id: string) => send<void>('DELETE', `/searches/${id}`),
  busHealth: (id: string, retry = false) =>
    request<BusHealth | { status: 'pending' } | { status: 'failed'; error: string }>(`${m(id)}/bus-health${retry ? '?retry=true' : ''}`),

  diagnostics: (id: string, links: string, retry = false) =>
    request<Diagnostics | { status: 'pending' } | { status: 'failed'; error: string }>(`${m(id)}/diagnostics?${new URLSearchParams({ links, ...(retry && { retry: 'true' }) })}`),
  diagnostic: (id: string, links: string, row: number) =>
    request<{ request: DiagnosticMessage | null; response: DiagnosticMessage | null; sources: NamesSource[] }>(`${m(id)}/diagnostics/${row}?${new URLSearchParams({ links })}`),
  /** Whether the numbers in DIDs are in the list of signals already, and how many groups they are. */
  didSignals: (id: string) => request<{ status: 'none' | 'pending' | 'failed' | 'ready'; groups: number }>(`${m(id)}/diagnostics/signals`),

  namesFiles: (workspace: string | null) => request<NamesFile[]>(at('/names', workspace)),
  uploadNames: (workspace: string | null, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<NamesFile>(at('/names', workspace), { method: 'POST', body })
  },
  removeNames: (file: string) => send<void>('DELETE', `/names/${file}`),
  usedNames: (id: string) => request<UsedNames[]>(`${m(id)}/names`),
  useNames: (id: string, file: string) => send<void>('PUT', `${m(id)}/names/${file}`),
  /** Which ECU or variant of the file is this one? Empty: none. null: found by its identifiers. */
  chooseNames: (id: string, file: string, ecu: number, layer: string | null) => send<void>('PUT', `${m(id)}/names/${file}/choice`, { ecu, layer }),
  stopNames: (id: string, file: string) => send<void>('DELETE', `${m(id)}/names/${file}`),
  startingNames: (id: string, links: string) => request<string[][]>(`${m(id)}/diagnostics/names?${new URLSearchParams({ links })}`),

  checkNames: (workspace: string | null) => request<CheckNames & { known: KnownAlgorithm[] }>(at('/check-names', workspace)),
  tryChecksum: (id: string, body: ChecksumPlace & { formula: string } & Protected) => send<ChecksumTry>('POST', `/measurements/${id}/checksum-formula`, body),
  /** The same for many checksums. The answer has their order. */
  tryChecksums: (id: string, body: { places: ChecksumPlace[]; formula: string } & Protected) => send<ChecksumFit[]>('POST', `/measurements/${id}/checksum-formula/many`, body),
  saveCheckNames: (workspace: string | null, names: CheckNames) => send<CheckNames>('PUT', at('/check-names', workspace), names),

  frames: (id: string, filter: TraceFilter, sort: TraceSort, offset: number, limit: number, signal?: AbortSignal) =>
    request<Frame[]>(`${m(id)}/frames?${traceParams(filter, { offset, limit }, sort)}`, { signal }),
  exportFrames: (id: string, filter: TraceFilter, sort: TraceSort, body: FramesExport) => fileFrom(`${m(id)}/frames/export?${traceParams(filter, {}, sort)}`, body),
  frameCount: (id: string, filter: TraceFilter, signal?: AbortSignal) =>
    request<{ count: number }>(`${m(id)}/frames/count?${traceParams(filter)}`, { signal }),
  seek: (id: string, filter: TraceFilter, sort: TraceSort, t_ns: number) =>
    request<{ offset: number }>(`${m(id)}/frames/seek?${traceParams(filter, { t_ns }, sort)}`),
  /** The next row with these bytes or this message after a frame, or the one before it. */
  find: (id: string, filter: TraceFilter, sort: TraceSort, what: { bytes: string } | { like: string; page?: string; pdu?: string }, after: number | undefined, back: boolean) =>
    request<{ number: number; count: number; offset: number } | null>(`${m(id)}/frames/find?${traceParams(filter, { ...what, back: String(back), ...(after === undefined ? {} : { after }) }, sort)}`),
  identifiers: (id: string) => request<Identifier[]>(`${m(id)}/frames/identifiers`),
  latestFrames: (id: string, filter: TraceFilter, t_ns: number | null, signal?: AbortSignal) =>
    request<Frame[]>(`${m(id)}/frames/latest?${traceParams(filter, t_ns === null ? {} : { t_ns })}`, { signal }),
  frameSignals: (id: string, { frame, pdu }: Pick<Frame, 'frame' | 'pdu'>) =>
    request<DecodedValue[]>(`${m(id)}/frames/${frame}/signals${pdu ? `?first=${pdu.first}` : ''}`),

  databases: (workspace: string | null) => request<Database[]>(at('/databases', workspace)),
  uploadDatabase: (workspace: string | null, file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<Database>(at('/databases', workspace), { method: 'POST', body })
  },
  removeDatabase: (id: string) => send<void>('DELETE', `/databases/${id}`),
  databaseMessages: ({ id, cluster }: DatabaseBus) => request<{ unread: number; messages: DatabaseMessageRow[] }>(`/databases/${id}/messages?${new URLSearchParams({ cluster })}`),
  databaseMessage: ({ id, cluster }: DatabaseBus, number: number) => request<DatabaseMessage>(`/databases/${id}/messages/${number}?${new URLSearchParams({ cluster })}`),
  compareDatabases: (before: DatabaseBus, after: DatabaseBus, pairs: PairsByHand) => request<DatabaseComparison>(`/databases/compare?${both(before, after)}&${new URLSearchParams({ ...pairs })}`),
  similarMessages: (before: DatabaseBus, after: DatabaseBus, pairs: PairsByHand, side: 'before' | 'after', number: number, text: string) =>
    request<SimilarMessage[]>(`/databases/compare/similar?${both(before, after)}&${new URLSearchParams({ ...pairs, side, number: String(number), text })}`),
  comparisonReview: (files: ReviewedFiles) => request<ComparisonReview>(`/databases/compare/review?${new URLSearchParams({ ...files })}`),
  markReviewed: (body: ReviewedFiles & PairsByHand & { key: string; reviewed: boolean }) => send<ComparisonReview>('PUT', '/databases/compare/review', body),
  addReviewComment: (body: ReviewedFiles & PairsByHand & { key: string; text: string }) => send<ComparisonReview>('POST', '/databases/compare/review/comments', body),
  removeReviewComment: (id: string) => send<void>('DELETE', `/databases/compare/review/comments/${id}`),
  comparisons: (workspace: string) => request<KeptComparison[]>(at('/comparisons', workspace)),
  keepComparison: (files: ComparedFiles) => send<KeptComparison>('POST', '/comparisons', files),
  removeComparison: (id: string) => send<void>('DELETE', `/comparisons/${id}`),
  compareBuses: (before: string, after: string) => request<BusComparison[]>(`/databases/compare/buses?${new URLSearchParams({ before, after })}`),
  lostSignals: (before: DatabaseBus, after: DatabaseBus, pairs: PairsByHand) => request<LostSignal[]>(`/databases/compare/usage?${both(before, after)}&${new URLSearchParams({ ...pairs })}`),
  renameSignals: (before: DatabaseBus, after: DatabaseBus, pairs: PairsByHand, signals: { message: string; signal: string }[]) =>
    send<{ displays: number; checks: number; cases: number }>('POST', '/databases/compare/usage', { ...Object.fromEntries(both(before, after)), ...pairs, signals }),
  fitRecording: (id: string, before: DatabaseBus, after: DatabaseBus, channel: number | null) =>
    request<DatabaseFit>(`/databases/compare/recording/${id}?${both(before, after)}${channel === null ? '' : `&channel=${channel}`}`),
  readValues: (id: string, before: DatabaseBus, after: DatabaseBus, numbers: { before: number; after: number }, channel: number | null) =>
    request<DatabaseValues>(`/databases/compare/recording/${id}/values?${both(before, after)}&before_number=${numbers.before}&after_number=${numbers.after}${channel === null ? '' : `&channel=${channel}`}`),
  canChannels: (id: string) => request<CanChannel[]>(`${m(id)}/can-channels`),
  attachments: (id: string) => request<Attachment[]>(`${m(id)}/databases`),
  /** Which files of the library fit which channel. With `files`, only these. */
  fittingDatabases: (id: string, files: string[] = []) =>
    request<FittingDatabases>(`${m(id)}/databases/fitting?${new URLSearchParams(files.map((x) => ['file', x]))}`),
  attach: (id: string, database_id: string, can_channel: number, cluster = '') =>
    send<Attachment>('POST', `${m(id)}/databases`, { database_id, can_channel, ...(cluster && { cluster }) }),
  /** Another version of an attached file. Signals with the same names stay the same. */
  replaceDatabase: (id: string, attachment: string, { database_id, cluster }: { database_id: string; cluster: string }) =>
    send<Attachment>('PUT', `${m(id)}/databases/${attachment}`, { database_id, cluster }),
  detach: (id: string, attachment: string) =>
    send<void>('DELETE', `${m(id)}/databases/${attachment}`),
}
