/** All times are integer nanoseconds from the start of the measurement. */

export type Status = 'UPLOADING' | 'QUEUED' | 'INDEXING' | 'READY' | 'FAILED' | 'CANCELED' | 'WAITING' // the last one: a video whose recording is not there yet
export type Method = 'previous' | 'nearest' | 'linear' | 'exact'

export interface Measurement {
  id: string
  filename: string
  format: string // its extension: mf4, blf, zip, avi, …
  size_bytes: number
  processed_bytes: number
  status: Status
  progress: number
  error: string | null
  warnings: string[]
  start_time_ns: string | null
  duration_ns: number | null
  frame_count: number | null
  keep: boolean
  shared: boolean
  mine: boolean // the user may change and delete it
  workspace_id: string | null // null: only this recording is shared, not its workspace
  folder_id: string | null
  owner: string | null // of the workspace
  uploaded_by: string | null
  checks: CheckResult | null // null: nothing is checked
  video: RecordingVideo | null
  changed: { source_id: string; source_name: string; count: number; notes: string[] } | null // it was made from another recording. null: it was recorded like this
  archive_id: string | null // of the ZIP it came in
  archive_path: string | null // 'drives.zip/monday/a.mf4'
  created_at: string
  last_opened_at: string
  expires_at: string | null
  live: string[] // names of the people who look at it together now. Only in the list of recordings
  unconfirmed: number // answers of the assistant that nobody has confirmed. Only in the list, for people who can edit
  working: { id: string; question: string; by: string; step: number; most_steps: number; paused: boolean; asks: boolean }[] // asks: it waits for an answer of this person. questions that the assistant works on. Only in the list
}

export type ChangeKind = 'set' | 'ramp' | 'add' | 'multiply' | 'freeze' | 'invert' | 'remove' | 'delay' | 'insert'

/** One change of a recording, see backend/app/processing/changes.py. All times are those of the original. */
export interface Change {
  kind: ChangeKind
  channel: number
  can_id: number
  extended: boolean
  message: string // only to be read by people
  signal?: string | null
  start_ns?: number | null // missing: from the start
  end_ns?: number | null // missing: until the end
  value?: number | null
  end_value?: number | null // of a ramp
  delay_ns?: number | null
  data?: string | null // of a message that is added, in hex
  cycle_ns?: number | null // missing: one frame
}

/** How a recording was made from another one. */
export interface Changes {
  source_id: string | null // null: it was deleted, or the user cannot open it
  source_name: string
  repair: boolean
  changes: Change[]
  counts: number[] | null // frames that each change has reached
  notes: string[]
}

export interface ChangeableSignal {
  name: string
  unit: string
  min: number | null // what its bits can say. null: any number
  max: number | null
  values: { value: number; text: string }[] // its states
  role: 'counter' | 'checksum' | null
  known: boolean // a checksum that can be calculated
  whole: boolean
}
export interface ChangeableMessage { name: string | null; frames: number; cycle_ns: number | null; signals: ChangeableSignal[] }

/** A place in the graph, said by what is there, because every window has other sizes. */
export interface LivePointer {
  t: number | null // null: at a signal in the legend
  y: number | null // in the lane, from 0 at the top to 1
  lane: string | null // ID of a signal in it
  signal: string | null // ID of the curve
  row: string | null // in the comparison of two databases
}

/** One browser window in a session. */
export interface LivePerson {
  client: string
  name: string
  following: boolean // sees what the one with control does
  pointer: LivePointer | null
  mark: LivePointer | null // “look here”, for some seconds
  asks: boolean // for control
  may_take: boolean // has got no answer to that
}

/** What people can work on together: the part of the address in the API. */
export type Room = `measurements/${string}` | `comparisons/${string}`

export interface LiveAnswer {
  leader: string | null // client of the one with control. null: this person has left
  seq: number
  state: unknown // null: still the one with the number that was sent
  people: LivePerson[]
  called: number // another one each time when all are asked to look
  changes: Record<string, string> // for each part of what is saved: another text when it has changed
}

/** What the automatic checks have found in a recording. */
export interface CheckResult {
  state: 'PENDING' | 'DONE'
  stale: boolean // the checks were changed since then
  items: CheckItem[]
  checked_at: string | null
}
/** `problem`: why it could not be checked */
export type CheckItem = { name: string; problem?: string } & (
  | { kind: 'bus'; counts: Partial<Record<FindingKind, number>>; limit: number }
  | ({ kind: 'search'; id: string; total?: number; total_ns?: number; first_ns?: number | null } & Partial<PatternResult>)
  | { kind: 'cases'; found: FoundCase[]; checked: number; unchecked: number }
  | { kind: 'job' }
)
/** A solved case whose pattern is in the recording. */
export interface FoundCase { id: string; name: string; total: number; total_ns: number; first_ns: number }
/** What a search with a name pattern has found: the signals that made it true, and how many were looked at. */
interface PatternResult { signals: string[]; more: number; checked: number; unchecked: number }
export type FindingKind = 'timing' | 'counter' | 'checksum' | 'invalid' | 'error' | 'state' | 'dbc'
export interface BusRule { on: boolean; kinds: FindingKind[]; limit: number }
export interface NamedSignal { name: string; group: string; source: string }
/** A search for events that belongs to the workspace. Signals have names, because every recording has other IDs. */
export interface SearchCheck extends NamedSearch { name: string }
export interface NamedSearch {
  conditions: (Compared & { signal?: NamedSignal | null })[]
  match: 'all' | 'any'
  min_duration_ns: number
  computed: { name: string; unit: string; formula: string; inputs: Record<string, NamedSignal> }[]
}
export interface Checks { bus: BusRule; searches: (SearchCheck & { id: string })[]; cases: number; recordings: number; outdated: number }

export type BulkAction = 'move' | 'folder' | 'keep' | 'release' | 'check' | 'delete' | 'restore' | 'remove'
export interface BulkResult { done: string[]; problems: { id: string; filename: string | null; detail: string }[] }
interface Trashed { id: string; size_bytes: number; trashed_at: string; gone_at: string }
export interface Trash {
  days: number
  workspaces: (Trashed & { name: string; recordings: number })[]
  recordings: (Trashed & { filename: string; format: string; workspace: string; trashed_by: string | null })[]
}

export interface RecordingVideo { id: string; filename: string; duration_ns: number; start_ns: number } // start_ns: time in the recording at which it begins
export interface ComingVideo { id: string; filename: string; status: Status; progress: number; error: string | null }
export interface VideoState {
  video: RecordingVideo | null
  coming: ComingVideo | null // on its way to this recording, or not usable
  waiting: ComingVideo[] // in the workspace, without a recording of the same name
}

/** `authors`: who made the tool. Empty: nothing is shown. */
export interface AuthConfig { authority: string; client_id: string; authors: string[] }
export type UserRole = 'admin' | 'member' | 'visitor'
/** What not everybody can use, see services/roles.py. The browser asks for these and never for the role. */
export type Feature = 'workspaces' | 'share' | 'keep' | 'ai' | 'keys'
export interface User { id: string; name: string; username: string; role: UserRole; features: Feature[]; signals: number | null; team: { id: string; name: string } | null } // null: as many signals at once as the graph can show
/** Behind the bell. `link` is an address in the tool, such as #/admin. */
export interface Notification { id: string; topic: Topic; title: string; text: string; link: string; at: string; read: boolean }
export type Topic = 'teams' | 'workspaces' | 'feedback' | 'server'
/** `address` is null when this person gets no e-mails from this server. */
export interface Notifications { unread: number; items: Notification[]; mail: { address: string | null; topics: Partial<Record<Topic, boolean>> } }
/** For administrators. Without a sender, the server is not set up for e-mails. */
export interface MailReport { sender: string | null; problems: number }
export type PartState = 'good' | 'warning' | 'bad' | 'off'
/** `at`: the last sign of life. `since`: when it stopped working. */
export interface ServerPart { part: string; state: PartState; text: string; at: string | null; since: string | null }
export interface FailedJob { id: string; kind: string; error: string; at: string; measurement_id: string; filename: string }
export interface ServerReport { parts: ServerPart[]; failed: FailedJob[] }
export interface RoleChange { at: string; name: string; username: string; admin: boolean; by: string }

/** What everybody in a team can do in one of its workspaces. */
export type TeamAccess = 'none' | 'view' | 'edit'
export type TeamRole = 'manager' | 'member'
/** What everybody can see of a team, to choose the right one. */
export interface TeamListed { id: string; name: string; about: string; managers: string[]; people: number }
/** To join a team, or to create a `new` one. `answer` can be empty. */
export interface TeamRequest { team: string; new: boolean; cost_center: string; reason: string; state: 'waiting' | 'approved' | 'declined'; answer: string; unseen: boolean; created_at: string; decided_at: string | null; decided_by: string | null }
/** `waiting`: requests that I can answer. */
export interface MyTeam { role: UserRole; team: { id: string; name: string; role: TeamRole; waiting: number } | null; person_bytes: number; team_bytes: number; visitor_signals: number; request: TeamRequest | null }
export interface TeamInput { name: string; about: string; cost_center: string }
/** Answers requests for a manager. Days are those of UTC. Without a last day, until a manager ends it. */
export interface TeamProxy { user_id: string; name: string; first_day: string; last_day: string | null }
export interface TeamPerson { user_id: string; name: string; username: string; role: TeamRole; since: string; last_login_at: string | null; proxy: TeamProxy | null }
/** Somebody who wants to join a team, to create the `team` that is in it, or an `amount` more for the AI in this month. */
export interface TeamWaiting { id: string; name: string; username: string; from_team: string | null; reason: string; team: TeamInput | null; amount: number | null; created_at: string }
export interface TeamAnswered { id: string; name: string; amount: number | null; state: 'approved' | 'declined'; answer: string; at: string; by: string; for_: string | null }
/** Limits are amounts, or empty without one. */
export interface TeamChange { what: 'name' | 'cost_center' | 'ai_way' | 'most' | 'most_ai'; before: string; after: string; at: string; by: string }
/** With whose token a team asks the AI: each person with an own one, one of the team, or that of Meadas. */
export type AiWay = 'own' | 'team' | 'server'
export interface AiChoice { name: string; model: string }
/** `way` is null when nobody has chosen yet, and `used` is what counts. `own`: personal tokens are possible. */
export interface TeamAi { way: AiWay | null; used: AiWay; provider: string; model: string; ending: string; refused_at: string | null; choices: AiChoice[]; can_keep: boolean; own: boolean; server: AiChoice | null }
/** All amounts of money are whole millionths of the currency, see shared/money.ts. */
export type CostPart = 'people' | 'ai' | 'storage' | 'service' | 'correction'
export interface CostLine { part: CostPart; text: string; amount: number }
/** Of this month until now. `people`: what each person has spent for the AI, null when the server does not show it */
export interface TeamCosts { month: string; lines: CostLine[]; total: number; forecast: number; ai_days: { day: string; cost: number }[]; people: Record<string, { used: number; limit: number | null }> | null }
/** Work of the development team for one team. A negative amount is a credit. */
export interface TeamService { id: string; text: string; amount: number; feedback: number | null; state: 'waiting' | 'approved' | 'declined'; answer: string; created_at: string; decided_at: string | null; decided_by: string | null; decided_for: string | null }
export interface Objection { text: string; by: string; at: string; answer: string; answered_by: string | null; answered_at: string | null }
export interface Bill {
  id: string; month: string; name: string; cost_center: string; lines: CostLine[]; total: number; state: 'open' | 'charged'
  object_until: string; can_object: boolean; can_charge: boolean; created_at: string; charged_at: string | null; charged_by: string | null; objections: Objection[]
}
export interface PriceList { person: number; person_bytes: number; storage: number }
/** For 1 million tokens */
export interface ModelPrice { model: string; sent: number; received: number }
/** `active`: false as long as nothing has a price. `unpriced`: the model of Meadas, which cannot be used before it has one */
export interface Prices { currency: string; active: boolean; now: (PriceList & { month: string }) | null; next: (PriceList & { month: string }) | null; next_month: string; models: ModelPrice[]; unpriced: string | null }
export interface TeamCostRow { id: string; name: string; cost_center: string; used: AiWay; people: number; costs: Record<'people' | 'ai' | 'storage' | 'service', number>; total: number; most: number | null }
export interface ServiceWaiting { id: string; team_id: string; team: string; text: string; amount: number; created_at: string }
/** `billed`: the months with bills, the last one first */
export interface AllCosts { currency: string; month: string; teams: TeamCostRow[]; billed: string[]; services: ServiceWaiting[] }
/** `waiting`, `services` and `answered` are only there for who `answers`, and the cost center, the costs and the changes for who `manages`. */
export interface Team {
  id: string; name: string; about: string; manages: boolean; answers: boolean; proxy_for: string[]
  used_bytes: number; quota_bytes: number; recordings: number; workspaces: number; people: TeamPerson[]
  waiting: TeamWaiting[]; answered: TeamAnswered[]; cost_center: string | null; changes: TeamChange[]
  currency: string; services: TeamService[]; ai: TeamAi | null; costs: TeamCosts | null; most: number | null; most_ai: number | null; bills: Bill[]
}
export interface TeamRow { id: string; name: string; about: string; cost_center: string; managers: string[]; people: number; workspaces: number; used_bytes: number; quota_bytes: number; created_at: string }

/** A place for recordings with their DBC files, displays and names of counters. */
export interface Workspace {
  id: string
  name: string
  role: 'view' | 'edit' | 'owner' // what I can do. An administrator is like an owner everywhere
  mine: boolean // My workspace, which cannot be shared or deleted
  owner: string // the name of the team, or of the person whose My workspace it is
  team_id: string | null // null: it is My workspace of somebody
  team_access: TeamAccess
  examples: boolean // the sample recordings. Everyone can view them, and nobody can change them
  recordings: number
  size_bytes: number
  databases: number // DBC, ARXML, KCD and SYM files in its library
  members: number // the people who are chosen
  as_admin: boolean // not shared with me: I only see it as an administrator
  is_new: boolean // shared with me, and I have not opened it yet
  link_key: string | null // only for owners. null: there is no link
  link_edit: boolean // what people can do who come by the link
}
/** Of somebody else, for an administrator to choose. `more`: there are more than these. */
export interface OthersWorkspace { id: string; name: string; owner: string; owner_username: string; recordings: number; size_bytes: number; databases: number }
export interface OthersWorkspaces { workspaces: OthersWorkspace[]; more: boolean }
export type LinkAccess = 'off' | 'view' | 'edit'
export interface FoundPerson { name: string; username: string }
/** Somebody has a link to one of my workspaces, but no access. */
export interface AccessRequest { workspace_id: string; workspace: string; user_id: string; name: string; username: string; filename: string | null; at: string }

export type FolderColor = 'grey' | 'red' | 'orange' | 'yellow' | 'green' | 'blue' | 'purple' | 'pink'
export interface Folder { id: string; name: string; color: FolderColor; tags: string[] }
/** Of the report for administrators. Days are those of UTC. */
export interface WorkspaceRow extends Workspace {
  owner_username: string // empty for a team
  uploads: number // in the chosen time
  created_at: string
  last_used_at: string
  trashed_at: string | null
  gone_at: string | null
}
export interface PersonRow { id: string; name: string; username: string; role: User['role']; fixed: boolean; active: boolean; team_id: string | null; team: string | null; manager: boolean; used_bytes: number; quota_bytes: number; last_login_at: string }
export interface ReportDay { day: string; uploads: number; recordings: number | null; size_bytes: number | null }
/** The most people who were active in the same ten minutes, which began `at`. */
export interface PeopleDay { day: string; people: number; at: string | null }
export interface PeopleReport { since: string | null; history: PeopleDay[] }
/** `failed` of the questions had no useful answer. For `uncounted` ones the endpoint has not said the tokens. */
export interface AiNumbers { questions: number; failed: number; uncounted: number; prompt_tokens: number; answer_tokens: number; seconds: number }
export interface AiDay extends AiNumbers { day: string }
export interface AiUse extends AiNumbers { kind: 'search' | 'vehicle' | 'find' | 'assistant'; model: string; token: AiWay }
/** `people` by the ID of the user */
export interface AiReport { since: string | null; history: AiDay[]; uses: AiUse[]; people: Record<string, AiNumbers>; suggestions: Record<By, { kept: number; changed: number }> }
/** What the person who is signed in has used with own tokens. `since` is null when there was no question yet. */
export interface AiOwnUsage { days: number; since: string | null; history: AiDay[]; uses: AiUse[] }
/** Seconds are sums. `whole` is of the files that are read from the beginning to the end. */
export interface FileTimes {
  files: number; size_bytes: number; uploads: number; upload_bytes: number; upload_seconds: number; wait_seconds: number
  read_seconds: number; read_longest: number; whole_bytes: number; whole_seconds: number; prepared: number; prepare_seconds: number
}
export interface FileTimesDay extends FileTimes { day: string }
export interface FileTimesFormat extends FileTimes { format: string }
/** `filename` is null when the recording is gone, `upload_seconds` when it had no upload of its own, `prepare_seconds` when nobody has looked at a signal yet. */
export interface FileTimesRow {
  id: string; at: string; filename: string | null; workspace: string | null; format: string; size_bytes: number
  upload_seconds: number | null; wait_seconds: number; read_seconds: number; prepare_seconds: number | null
}
export interface FileTimesReport { since: string | null; history: FileTimesDay[]; formats: FileTimesFormat[]; latest: FileTimesRow[]; slowest: FileTimesRow[] }
export interface Report {
  days: number
  times: FileTimesReport
  ai: AiReport | null
  since: string | null
  history: ReportDay[]
  together: PeopleReport
  disk_total: number
  disk_free: number
  disk_warn_percent: number
  disk_block_percent: number
  trash_bytes: number
  nobody_recordings: number
  nobody_bytes: number
  workspaces: WorkspaceRow[]
  teams: TeamRow[]
  people: PersonRow[]
}
export type FeedbackKind = 'bug' | 'feature' | 'improvement' | 'support'
export type FeedbackState = 'new' | 'planned' | 'active' | 'done' | 'declined'
export type FeedbackPriority = 'low' | 'normal' | 'high'
/** A bug, a wish or a question of somebody about the tool. */
export interface FeedbackRow {
  id: string
  number: number
  kind: FeedbackKind
  title: string
  state: FeedbackState
  by: string
  mine: boolean
  unseen: boolean // I have not read the answer yet
  comments: number
  created_at: string
  updated_at: string
}
export interface BoardRow extends FeedbackRow { priority: FeedbackPriority; assigned_to_id: string | null; assigned_to: string | null; waiting: boolean }
/** `priority` and `assigned_to_id` are only for administrators. `pictures` are IDs. */
export interface Feedback extends FeedbackRow { text: string; page: string; about: string; can_delete: boolean; priority: FeedbackPriority | null; assigned_to_id: string | null; pictures: string[]; said: { id: string; by: string; text: string; at: string; pictures: string[] }[] }
export interface Board { rows: BoardRow[]; older: number; administrators: { id: string; name: string }[] }
export type NewFeedback = Pick<Feedback, 'kind' | 'title' | 'text' | 'page' | 'about'>
export type FeedbackChange = Partial<Pick<BoardRow, 'kind' | 'state' | 'priority' | 'assigned_to_id'>>
/** What is new for me, and on the board, which only administrators have. */
export interface FeedbackNews { answers: number; board: number | null }

export interface Member { user_id: string; name: string; username: string; can_edit: boolean }

/** With it, a program uploads to one workspace. */
export interface AccessKey { id: string; name: string; ending: string; by: string; mine: boolean; created_at: string; expires_at: string; used_at: string | null; works: boolean }
export interface NewAccessKey extends AccessKey { key: string } // only in the answer when it is made

export interface UploadState {
  status: 'uploading'
  id: string
  chunk_bytes: number
  total_chunks: number
  received: { index: number; sha256: string | null }[]
}
/** The user already has this file. */
export interface Duplicate { status: 'duplicate'; measurement: Measurement }

export interface StorageUsage {
  total_bytes: number
  free_bytes: number
  used_percent: number
  warning: boolean
  blocked: boolean
  expire_days: number
  trash_days: number
  max_upload_bytes: number
  own_bytes: number
  quota_bytes: number
  team: { id: string; name: string; used: number; quota: number } | null
}

export interface SignalInfo {
  id: string
  name: string
  unit: string
  comment: string
  kind: 'numeric' | 'text' | 'unsupported'
  discrete: boolean
  value_table: Record<string, string> | null
  origin?: string // its control unit, when an MF4 file says it for each signal
  formula: string | null // computed signals only
  inputs: Record<string, string> | null // name in the formula -> signal ID
}

/** Names that the bus health takes for live counters and checksums, besides the usual ones, and how checksums are calculated. */
export interface CheckNames { counters: string[]; checksums: string[]; algorithms: Algorithm[]; uses: AlgorithmUse[] }
export interface Algorithm { name: string; formula: string }
/** The standard ones, which cannot be changed. */
export interface KnownAlgorithm extends Algorithm { group: string; about: string }
/** An empty message means all of them. The values are as the user has typed them, first and last are the protected bytes. */
export interface AlgorithmUse extends Protected { message: string; signal: string; algorithm: string }
export interface Protected { values: Record<string, string>; first: number | null; last: number | null }
/** pdu: the name of a PDU in this container. */
export interface ChecksumPlace { channel: number; can_id: number; extended: boolean; pdu: string | null; signal: string }
export interface ChecksumFit {
  needs: { name: string; signal: string | null }[] // names in the formula, and the signal that is used without a value
  problem: string | null // why some or all frames could not be calculated
  frames: number // that were tried
  right: number
  fits: boolean // enough different frames are right
}
export interface ChecksumTry extends ChecksumFit {
  better: string | null // the same formula with a constant that makes it right
  rows: { t_ns: number; data: string; received: string; computed: string }[] // wrong ones, or some if all are right
}

/** Where a counter starts and ends, from its DBC. null: the DBC does not say it, or there is none. */
export interface CounterRange { status: 'ready'; low: number | null; high: number | null }

export interface ComputedSignal {
  name: string
  unit: string
  formula: string
  inputs: Record<string, string>
}

export interface ExportRequest {
  signal_ids: string[]
  start_ns: number
  end_ns: number
  format: 'csv' | 'mf4'
  raster_ns: number | null
}

/** Pairs of two signals, in the order of time. Points that cover each other are left out. */
export interface XyData { status: 'ready'; samples: number; t_ns: number[]; x: number[]; y: number[] }

/** One bar: values from `low` to below `high`, or one state. `count` and `longest_ns` are only known for states. */
export interface HistogramBar { low: number; high: number; time_ns: number; samples: number; count?: number; longest_ns?: number }
/** How long a signal had which values. A value counts from its sample until the next one. */
export interface HistogramData {
  status: 'ready'; kind: 'states' | 'values'; bars: HistogramBar[]
  samples: number; invalid: number; time_ns: number; invalid_ns: number
  min: number | null; max: number | null; mean: number | null; p5: number | null; median: number | null; p95: number | null // weighted with the time
}
/** The amplitude of each frequency. */
export interface SpectrumData {
  status: 'ready'; hz: number[]; amplitude: number[]; peaks: { hz: number; amplitude: number }[]
  samples: number; interval_ns: number; resolution_hz: number; highest_hz: number
  parts: number // that were averaged
  bridged: number // part of the time without samples
}
export interface TableRows { rows_of: string; changes: boolean }
export type TableColumn = { id: string; status: 'ready'; values: (number | string | null)[]; fresh: boolean[] } | { id: string; status: 'pending' | 'failed' | 'unsupported' | 'empty' }
export interface TablePage { status: 'ready'; total: number; t_ns: number[]; columns: TableColumn[] }

/** What a signal is in the vehicle view. */
export type Wheel = 'wheel_speed_fl' | 'wheel_speed_fr' | 'wheel_speed_rl' | 'wheel_speed_rr'
export type VehicleRole = 'speed' | Wheel | 'yaw_rate' | 'acceleration_x' | 'acceleration_y' | 'steering' | 'brake' | 'gear' | 'latitude' | 'longitude'
  | 'turn_signal' | 'turn_left' | 'turn_right' | 'hazard' | 'low_beam' | 'high_beam' | 'fog_front' | 'fog_rear' | 'brake_light' | Instrument | Telltale | Door
/** What the dashboard shows as a number: in rpm, kW (less than 0 while it charges), degC, % and km. */
export type Instrument = 'engine_speed' | 'power' | 'coolant_temperature' | 'battery_temperature' | 'outside_temperature' | 'fuel_level' | 'battery_level' | 'range' | 'odometer' | 'brake_pressure' | 'pedal_pressure' | 'steering_speed'
/** Lamps of the dashboard. */
export type Telltale = 'check_engine' | 'oil_pressure' | 'coolant_hot' | 'charging' | 'brake_system' | 'parking_brake' | 'abs' | 'esc' | 'airbag' | 'seat_belt' | 'tyre_pressure'
  | 'fuel_low' | 'door_open' | 'ready' | 'power_limited' | 'ev_system'
/** What can be open: the doors by their place, the trunk and the hood. */
export type Door = 'door_fl' | 'door_fr' | 'door_rl' | 'door_rr' | 'trunk' | 'hood'
/** Lamps that the picture shows. The sides are those of the turn signal, which the hazard lights use too. */
export type CarLamp = 'left' | 'right' | 'low_beam' | 'high_beam' | 'fog_front' | 'fog_rear' | 'brake_light'
export type VehicleMethod = 'all' | 'gps' | 'yaw_rate' | 'wheels' | 'lateral' | 'steering' | 'straight'
/** Where a sensor is, in metres from the middle of the rear axle and degrees to the left, and how it measures. */
export interface SensorOptions { x: number; y: number; z: number; yaw: number; objects_right: boolean; objects_ground: boolean; objects_center: boolean; lanes_right: boolean }
export interface VehicleOptions {
  wheelbase: number; ratio: number; yaw_right: boolean; steering_right: boolean; acceleration_right: boolean; path: 'auto' | Exclude<VehicleMethod, 'straight'>
  track: number; wheel_radius: number; speed_signal: boolean
  objects_right: boolean; objects_ground: boolean; objects_center: boolean; objects_from: number; objects_from_z: number; lanes_right: boolean; lanes_from: number // of the signals without the name of a sensor
  sensors: Record<string, SensorOptions>
}
/** What the DBC file does not say, or says differently: factor * value + offset, in this unit. */
export interface Adjust { factor: number; offset: number; unit: string; values: Record<string, string> }
/** Signals by what they are: a VehicleRole, or around the car, such as object.3.distance_x and front_camera/lane.left.offset. */
/** `learned`: what is known in the workspace, and how many people have confirmed it. */
export interface VehicleSetup { known: boolean; signals: Record<string, string>; adjust: Record<string, Adjust>; options: VehicleOptions; learned?: Record<string, number> }
/** Who has suggested a signal: its name, the learned signals of the workspace, or the AI. */
export type By = 'name' | 'memory' | 'ai'
export interface NamedSignal { name: string; group: string; source: string; adjust?: Adjust }
/** What people of a workspace have confirmed. {n} stands for a number: Z{n}_lx is the distance of every object. */
export interface LearnedSignal {
  kind: 'input' | 'same' // an input of the vehicle view, or another name of the same signal
  meaning: string
  meaning_group: string
  meaning_unit: string
  name: string
  group: string
  source: string
  unit: string
  details: { adjust?: Adjust; options?: Record<string, number | boolean>; states?: Record<string, string> }
}
export interface Learned extends LearnedSignal { key: string; right: number; wrong: number; mine: boolean; updated_at: string }

type Series = (number | null)[]
/** Values over time, by the names of backend/app/processing/vocabulary.py. null: not known. States are places in `texts`. */
export type Told = Partial<Record<string, Series>>
/** Its key is its number, or front_radar/3 for a sensor with a name. */
export interface Thing { key: string; [value: string]: Series | string | undefined }
/** One object. Metres from the rear axle, or from the sensor when the key has its name: front_radar/3. null: not seen. */
export interface RoadUser extends Thing { distance_x: Series; distance_y: Series }
export interface SurroundingsData {
  status: 'ready'
  t_ns: number[]
  objects: RoadUser[]
  signs: Thing[]
  lights: Thing[]
  lanes: Record<string, Told & { offset: Series }> // left, front_camera/left
  spaces: Record<string, { points: { x: Series; y: Series }[]; confidence?: Series }> // these and the next ones by the sensor
  road: Record<string, Told>
  limit: Record<string, Told>
  health: Record<string, Told>
  functions: Record<string, Told> // of the car itself, such as aeb
  texts: string[]
  means: string[] // of the text at the same place. '' is not known
  notes: string[]
}

/** The numbers of an input in this recording. Meanings are '' when they are not known. */
export interface Meanings {
  status: 'ready'
  choices: string[]
  understood: boolean // false: it is only shown as it is written
  state: boolean // false: it is measured, and only numbers with a text are listed
  free: boolean // every other text is shown too
  scaled: boolean // a factor, an offset and a unit can matter
  many: boolean // too many different numbers for a state
  unit: string
  unit_problem: string // what is wrong with the unit that is used, '' when it fits
  unit_usual: string // what is used when there is no unit at all
  numbers: MeaningOfNumber[]
  reverse: string | null // the number that seems to be the reverse gear
}
/** here: it is in the recording. means: of the text in the file, own: of that of the user, alone: how it is read without both. */
export interface MeaningOfNumber { number: string; here: boolean | null; text: string; means: string; own: string; alone: string }

/** The car over time. Positions are in metres and angles in radians, to the left. null: not known. */
export interface VehicleData {
  status: 'ready'
  duration_ns: number | null // of the recording. In MF4 files it is only known after the first signal is read
  method: VehicleMethod
  methods: VehicleMethod[]
  notes: string[]
  stops: number
  offset: number | null // of the yaw rate, in degrees per second
  gaps: number
  t_ns: number[]
  x: (number | null)[]
  y: (number | null)[]
  heading: number[]
  values: Partial<Record<VehicleRole, (number | null)[]>>
  speed: (number | null)[] | null // m/s, less than 0 backwards
  from_wheels: boolean // the speed
  scale: number | null // true speed / speed of the signals, measured with GPS
  helped: number | null // seconds in which the speed is from the acceleration. null: without one
  slips: Partial<Record<Wheel, boolean[]>>
  wheel: (number | null)[] | null
  braking: boolean[] | null
  backwards: boolean[] | null
  lamps: Partial<Record<CarLamp, boolean[]>> // only those that a signal tells
  instruments: Partial<Record<Instrument, (number | null)[]>>
  telltales: Partial<Record<Telltale | Door, boolean[]>>
}

/** A comment on one recording. A point in time ends where it starts. */
export interface Bookmark extends TimeRange { id: string; text: string; updated_at: string }

export interface SavedDisplay { id: string; name: string; content: unknown; updated_at: string; standard: boolean }

export interface Group {
  id: string
  name: string
  kind: 'native' | 'decoded' | 'computed' | 'uds' // uds: numbers that a tester has read
  source: string
  sample_count: number
  state: 'PENDING' | 'QUEUED' | 'READY' | 'FAILED'
  error: string | null
  signals: SignalInfo[]
}

type NotReady = { id: string; status: 'pending' | 'failed' | 'unsupported' | 'empty'; error?: string }

export interface SeriesData {
  id: string
  status: 'ready'
  kind: SignalInfo['kind']
  discrete: boolean
  value_table: Record<string, string> | null
  t_ns: number[]
  values: (number | null)[]
  index: number[] // position of each point in the recording
  samples: number
  reduced: boolean
  first_ns: number | null // of all its samples, also outside of the range that was asked for
  last_ns: number | null
}
export type SignalResult = SeriesData | NotReady

export interface ProbeValue {
  quality: 'exact' | 'held' | 'nearest' | 'interpolated' | 'invalid' | 'unavailable'
  value: number | string | null
  text: string | null
  sample_t_ns: number | null
  next_t_ns: number | null
}
/** Where another recording belongs, and the signals that say so. `fit`: 1 is the same shape. */
export interface Aligned { status: 'ready'; offset_ns: number; signals: { a: string; b: string; fit: number }[] }

export type ProbeResult =
  | { id: string; status: 'ready'; method: Method; p1: ProbeValue; p2: ProbeValue; delta: number | string | null }
  | NotReady

export type StatisticsResult =
  | {
      id: string
      status: 'ready'
      count: number
      invalid: number
      min: number | null
      max: number | null
      mean: number | null
      rms: number | null
      deviation: number | null
    }
  | NotReady

export type Operator = '<' | '<=' | '=' | '!=' | '>=' | '>' | 'invalid'
/** What signals are compared with. With `pattern`, it is any signal with such a name, and `text` is a state instead of the value. */
export interface Compared { operator: Operator; value: number; pattern?: string | null; text?: string | null }
export interface EventQuery {
  conditions: (Compared & { signal_id?: string })[]
  match: 'all' | 'any'
  min_duration_ns: number
}
export interface TimeRange { start_ns: number; end_ns: number }
export interface EventList {
  status: 'ready'
  duration_ns: number | null
  total: number // `events` holds only the first 5,000
  total_ns: number
  events: (TimeRange & { signals?: number[]; more?: number })[] // positions in `checked` of those that made it true, and how many more
  checked?: CheckedSignal[] // only when a condition has a pattern
}
/** A signal that was found with a pattern, and when it was true during the events. */
export interface CheckedSignal {
  id: string
  name: string
  group: string
  source: string
  condition: number // position of the condition
  value: number | null // it was compared with. null: a text that several numbers have
  problem: string | null // why it was not checked
  times: number
  total_ns: number
  first: TimeRange | null
}

/** A signal as it is called where the search was written. */
export interface WantedSignal { name: string; group: string; source: string; unit: string; states: Record<string, number> }
/** A signal of another recording: value * factor + offset has the unit of the wanted one. */
export interface MatchedSignal {
  id: string
  name: string
  group: string
  source: string
  unit: string
  value_table: Record<string, string> | null
  factor: number
  offset: number
  states: Record<string, { value: number | null; text: string | null }> // by the text of the wanted one
  note: string | null
  people?: number // in the workspace who have confirmed it
}
/** From the AI, which also says how it knows it. */
/** Whether there is an AI for this person, and with which token it is asked. */
export interface AiState {
  available: boolean
  source_code: 'off' | 'server' | 'all'
  uses: AiWay // 'own' without an own token: the person has to enter one, or to choose the shared one
  shared: { kind: 'team' | 'server'; host: string; model: string } | null // of the team, or that of Meadas. null: only a personal one is possible
  month: { currency: string; used: number; limit: number | null; left: number | null; request: { amount: number; state: 'waiting' | 'approved' | 'declined'; answer: string } | null } | null // what the token of Meadas has cost this person in this month. null: nothing
  providers: AiProvider[]
  hours: number
  day: { used: number; limit: number } | null
  own: { ending: string; provider: string; model: string; used_at: string | null; outdated: boolean; until: string } | null
}
/** An AI that a person can choose. takes_own: false without HTTPS, where others could read the token on the way.
 *  sign_in: with GitHub, instead of entering a token */
export interface AiProvider { name: string; host: string; model: string; takes_own: boolean; sign_in: boolean }
/** A server for which people can enter an own token. cloud: Jira Cloud, which also needs the e-mail address of the account.
 *  can_keep: for all browsers of this person. works: it can be read, and its server is still in the settings */
export interface TokenServer {
  service: 'jira' | 'git'; address: string; host: string; cloud: boolean; allowed: boolean; can_keep: boolean
  own: { ending: string; email: string; kept: boolean; created_at: string; used_at: string; until: string | null; works: boolean } | null
}
export interface AccessTokens { servers: TokenServer[]; hours: number; unused_days: number }
export interface TokenInput { service: string; address: string; token: string; email: string; repository: string; keep: boolean; agreed: boolean }
/** `stage`: what its status belongs to, whatever it is called there */
export interface TicketRow { key: string; url: string; title: string; status: string; stage: 'new' | 'doing' | 'done' | '' }
/** text: exactly what the AI gets, with so many comments and changes in it */
export interface Ticket extends TicketRow { text: string; comments: number; changes: number; others: Pick<TicketRow, 'key' | 'url' | 'title' | 'status'>[] }
export interface AiSuggestion extends MatchedSignal { why: string }
/** `listed` of all signals were shown to the AI. */
export interface AiSignals { suggestions: AiSuggestion[][]; listed: number; of: number }
/** A signal that fits a description. `alike`: so many only differ from it in a number, such as those of 32 objects. */
export interface AiFound { id: string; name: string; group: string; source: string; unit: string; why: string; alike: number }
export interface AiFoundList { found: AiFound[]; listed: number; of: number }
/** object.{n}.distance_x is one input for `count` objects. */
export interface AiInput { input: string; name: string; count: number }
export interface AiVehicle { signals: Record<string, string>; found: AiInput[]; listed: number; of: number }

/** What a workspace knows, for the assistant and for people. A document is a file, whose text was taken over. */
export type KnowledgeKind = 'document' | 'case' | 'rule' | 'term' | 'skill'
/** Of a skill of the assistant. when: it chooses the skill by this, decide: what the results mean, avoid: what can go wrong */
export interface SkillTexts { when?: string; needs?: string; steps?: string; decide?: string; avoid?: string }
/** What a skill is about. The latter needs source code */
export type SkillArea = 'recording' | 'code'
/** draft: only used when a person chooses it, replaces: the skill of Meadas that it was made from, answers: the wrong ones that the AI has made it from */
export interface SkillDetails extends SkillTexts { area?: SkillArea; draft?: boolean; replaces?: string | null; answers?: string[] }
/** One that comes with Meadas (`builtin`), or an entry of the knowledge with the same ID. replaced: the workspace has an own version of it. The last ones: how many answers have used it, about how many of them people have said what it was, and in how many of these the assistant had named the cause */
export interface Skill {
  id: string
  title: string
  builtin: boolean
  area: SkillArea
  state: 'on' | 'draft' | 'outdated' | 'off' | 'replaced'
  replaces: string | null
  tags: string[]
  domain: string | null
  texts: Required<SkillTexts>
  by: string | null
  updated_at: string | null
  answers: number
  solved: number
  named: number
}
/** `actions`: what the assistant can do, with the names that a skill uses. `code`: only with source code */
export interface Skills { skills: Skill[]; actions: { title: string; code: boolean }[]; most: number; most_letters: number; most_when: number }
/** An answer that did not name the cause, or wrong ones too, and whose cause people know now. said: the wrong causes, named: the real one was among the others, skills: that were made from it */
export interface WrongAnswer { id: string; filename: string; question: string; by: string; created_at: string; said: string[]; named: boolean; case: { id: string; title: string }; skills: { id: string; title: string }[] }
/** What the AI proposes, and nothing of it is saved. missed: what the assistant did wrong, improves: a skill that is there already */
export interface SkillDraft extends Required<SkillTexts> { title: string; area: SkillArea; tags: string[]; missed: string; improves: { id: string; title: string; builtin: boolean } | null; answers: string[] }
/** Of a case. proof: how the cause was proved, not_it: what was ruled out and why, lesson: what to do the next time */
export interface CaseTexts { symptom?: string; cause?: string; proof?: string; not_it?: string; fix?: string; lesson?: string }
/** code: a pull request or a commit */
export interface TicketLink { url: string; key: string; code: boolean }
/** Of a case that somebody has kept from the tickets of an export. keys: the first ones of `count` */
/** files: how many the code of the fix has, that is kept with the case */
export interface FromTickets { keys: string[]; count: number; links: TicketLink[]; document: string; files: number }
/** A part of the code of a fix. path: empty for the messages of the commits */
export interface FixPart { name: string; path: string; text: string }
/** Tickets about one problem, and the case that the AI proposes. says: the words of the tickets, unknown: names that no ticket has, changes: of the source code, and why one could not be read, why_not: there is no case, alike: cases that are there already, case_id: the one that was written */
export interface TicketCase {
  id: string; state: 'nothing' | 'proposed' | 'kept' | 'declined'; count: number; keys: string[]; read: string[]; title: string
  case: CaseTexts; domain: string | null; says: { what: 'cause' | 'fix'; key: string; text: string }[]
  unknown: string[]; changes: { url: string; name: string; files: number; why_not: string }[]; why_not: string; links: TicketLink[]; alike: { id: string; title: string }[]; case_id: string | null
}
export type LeftOut = 'open' | 'refused' | 'no_problem' | 'short' | 'known'
/** left_out: tickets that nobody can learn from. code: changes of the source code can be read too. waiting: problems that the AI has not read yet */
export interface TicketCases { tickets: number; left_out: Partial<Record<LeftOut, number>>; code: boolean; problems: number; waiting: number; nothing: number; groups: TicketCase[] }
export interface KnowledgeEntry {
  id: string
  kind: KnowledgeKind
  title: string
  filename: string | null // of a document
  pages: number | null
  size: number // letters
  details: CaseTexts & SkillDetails & { text?: string; recording?: { id: string; filename: string }; requirements?: number; tickets?: number; solved?: number | null; from_tickets?: FromTickets; rejected?: number; drafts?: number; status?: StatusColumn; replaces?: { new: number; changed: number; removed: number } } // what was typed. `solved`: null when the file does not say it. `requirements`: how many a document has, and how many of them are rejected or a draft. `replaces`: what is different from its version before
  pattern: NamedSearch | null // of a case, to find it in new recordings
  tags: string[]
  domain: string | null // the part of the vehicle. null: nobody has sorted it yet
  outdated: boolean // people still find it, the assistant not
  start_here: boolean // new colleagues read it first
  unread: boolean // a case that one click has made. Nobody has checked its text yet
  state: 'waiting' | 'ready' | 'failed' // waiting: a document that the server reads soon
  error: string | null
  by: string
  updated_at: string
}
/** The steps of the assistant that have proved a case, with the names of their signals. `places`: in the source code, without its lines */
export interface Evidence {
  steps: { id: string; title: string; detail: string; text: string; signals: string[] }[]
  signals: { name: string; unit: string | null; group: string; source: string; origin: string | null }[]
  places: { path: string; line: number; function: string }[]
  code: { project: string; version: string }[]
}
/** What the AI proposes to write after a conversation. Nothing of it is saved. `more`: what is also useful for other recordings */
export interface DraftEntry { kind: 'rule' | 'term'; title: string; text: string; domain?: string | null; evidence: string[] }
export interface Draft { case: (Required<CaseTexts> & { title: string; domain: string | null; evidence: string[] }) | null; more: DraftEntry[] }
/** A search that can become the pattern of a case, and where it is from */
export interface PatternChoice { why: string; pattern: NamedSearch }
/** All of a conversation, to choose from for a case */
export interface AnswerSteps extends Evidence { patterns: PatternChoice[] }
/** A rule or a term that an answer has proposed, and what a person has said to it */
export interface Lesson extends DraftEntry { answer: 'kept' | 'no' | null }
/** An answer whose real cause nobody has said yet. `measurement_id` null: the recording was deleted. `said`: what the user has written about it in the conversation */
export interface AskBack { id: string; workspace_id: string; measurement_id: string | null; filename: string; question: string; created_at: string; causes: { number: number; title: string }[]; said: string }
export interface DraftInput extends CaseTexts { cause_number?: number; case: boolean; title?: string }
/** Which column of a file with requirements is their status. `columns`: all that can be it. `chosen`: a person has said it. `unknown`: how many of its values have no known meaning. `proposed`: looks like the status, but nobody has said it */
export interface StatusColumn { column: string | null; columns: string[]; chosen: boolean; unknown: number; proposed?: string | null }
/** What a status means for the assistant */
export type StatusMeaning = 'used' | 'draft' | 'rejected'
/** `known`: false means that it is only used because nobody has said anything. `empty`: requirements without a value */
export interface StatusChoices { proposed: string | null; columns: { name: string; empty: number; values: { value: string; count: number; meaning: StatusMeaning; known: boolean }[] }[] }
/** Of a requirement, from the column with its status */
export type Standing = 'rejected' | 'draft' | null
export interface Passage { number: number; page: number | null; heading: string; text: string; state: Standing }
export interface KnowledgeText extends KnowledgeEntry {
  parts: Passage[]
  recording_there: boolean // the one in which a case was found
  kept_analysis: string | null // the answer in the archive that a case is about
  sightings: { filename: string; measurement_id: string | null; total: number; seen_at: string }[] // recordings with its pattern, the newest ones. null: deleted
  seen_in: number // all of them
  evidence: Evidence | null // of a case that was written for an answer
  answer: string | null // this answer, if it is still there
  cause: number | null // which one of its causes it was
}
export interface KnowledgeHit extends Passage { entry: KnowledgeEntry }
/** `cause_number`: which cause of the answer `analysis_id` it was. `evidence`: the steps that prove the case, such as E4 */
export interface KnowledgeInput extends CaseTexts, SkillDetails { sharing?: 'local' | 'review' | 'auto'; kind: Exclude<KnowledgeKind, 'document'>; title: string; text?: string; pattern?: NamedSearch | null; measurement_id?: string; analysis_id?: string; cause_number?: number; evidence?: string[]; tags?: string[]; domain?: string | null; outdated?: boolean; start_here?: boolean }
/** Who says it: people have confirmed it, an entry says it, only the assistant has said it, or people have ruled it out */
export type GraphTrust = 'confirmed' | 'written' | 'proposed' | 'ruled_out'
/** A cause, a signal, a trouble code and so on, which connects entries and answers. `count`: in how many of them it is */
export interface GraphThing { kind: string; key: string; name: string; count: number; trust: GraphTrust | null }
export interface GraphLink extends GraphThing { trust: GraphTrust; weight: number; relation: string }
/** `entries`, `sessions`: how many were read. `comparing`: entries that still wait to be compared with the others */
export interface Graph { things: GraphThing[]; entries: number; sessions: number; comparing: number }
/** An entry, an answer about a recording, or one whose recording was deleted. `local`: false if another team has published it */
export interface GraphSource { id: string; origin: 'entry' | 'session' | 'archive'; kind: KnowledgeKind | null; title: string; local: boolean; at: string; measurement_id: string | null }
export interface GraphPoint { kind: string; key: string; name: string; links: GraphLink[]; sources: (GraphSource & { trust: GraphTrust; contradicted: boolean })[]; total: number; similar: GraphThing[] }
export interface GraphRelated extends GraphSource { via: { kind: string; key: string; name: string }[] }
/** Two entries that do not fit together. `possible`: only rules have found it, without an AI. `note`: why both are right, when a person has said it */
export interface KnowledgeConflict { id: string; kind: 'contradiction' | 'unclear' | 'possible'; why: string; sides: { id: string; title: string; kind: KnowledgeKind; says: string; local: boolean }[]; note: string | null; by: string | null; decided_at: string | null }
/** Its tags, its domains with the last one for all parts of the vehicle, and how many entries can still be sorted. `waiting`: documents that nobody has read yet */
export interface KnowledgeSummary { waiting: number; sets: { tags: string[]; count: number }[]; domains: { name: string; count: number }[]; unsorted: number; sort_at_once: number }
/** Solved cases whose pattern is in a recording. */
/** Whether a solved case is about the same vehicle, control unit and so on as a recording */
export interface FitReason { about: string; says: 'same' | 'partly' | 'other' | 'unknown'; text: string }
export interface KnownProblems { checking: boolean; found: { entry: KnowledgeEntry; total: number; total_ns: number; first_ns: number }[] }
/** What the knowledge could not answer. nothing: nothing in it has helped, wrong: people have ruled out all causes. */
export interface OpenQuestion { id: string; measurement_id: string; filename: string; question: string; by: string; created_at: string; why: 'nothing' | 'wrong'; searched: string[]; ruled_out: string[]; tags: string[] }

/** A question whose answer people have confirmed. Tests ask the assistant all of them. */
export interface StandardInput { measurement_id: string; question: string; expected: string; tags: string[] }
export interface StandardQuestion extends StandardInput { id: string; filename: string; by: string }
/** right: the first cause or the answer itself, named: among the other causes, none: skipped without an answer */
export type Verdict = 'right' | 'named' | 'wrong' | 'none'
export interface StandardTestRow { id: string; by: string; mine: boolean; note: string; model: string; entries: number; created_at: string; questions: number; verdicts: Record<Verdict, number> }
export interface StandardAnswer { id: string; measurement_id: string; filename: string; question: string; expected: string; verdict: Verdict | null; why: string; by: string | null; before: Verdict | null; result: AnalysisResult | null }
export interface StandardTest extends StandardTestRow { answers: StandardAnswer[]; problem: string | null }

/** A question to the assistant about a recording. The server works on it, or the browser asks for each step. */
/** `asking`: the assistant waits for an answer of who has asked */
export type AnalysisState = 'running' | 'asking' | 'done' | 'stopped' | 'failed'
/** What people have said about the causes of an answer. settled: there is nothing to confirm */
export type Outcome = 'open' | 'confirmed' | 'wrong' | 'settled'
/** `thread`: of its conversation, the ID of the first question. `begins`: the first question, if it is not this one */
/** `background`: the server works on it. Else the browser of who asked has to ask for each step, and it is `paused` while none does. */
export interface AnalysisRow { id: string; question: string; thread: string; begins: string; state: AnalysisState; background: boolean; paused: boolean; by: string; mine: boolean; created_at: string; outcome: Outcome | null; tickets?: TicketRow[] }
/** Something wrong that a ticket reports, in the words of the AI. `solved`: says the ticket */
export interface TicketIssue { ticket: string; title: string; solved: boolean }
export interface AnalysisStep {
  ticket?: TicketRow | null // that it has read
  id: string // E1, as the evidence of the causes calls it
  action: string // the tool of the server that it has used
  title: string
  why: string
  detail: string
  state: 'waiting' | 'done'
  text: string // exactly what the AI has got
  signals: string[]
  ranges: TimeRange[]
  search?: (EventSearch & { total: number }) | null // of a search for events, which can become the pattern of a case
  sources: { name: string; id: string; kind: KnowledgeKind; title: string; page: number | null; part: number; builtin?: boolean; requirement?: string }[] // builtin: a skill that comes with Meadas. requirement: its ID
  recordings: { name: string; id: string; filename: string }[]
  places?: CodePlace[] // lines of the source code that it has found or read
  logic?: LogicCheck[]
  setters?: Setters | null
  rule?: Rule | null
  requirement?: RequirementCheck | null
  cause?: TestedCause | null // that it has tested
  questions?: { question: string; why: string; choices: string[]; answer: string | null }[] // that the assistant has asked the user. answer: null until it is there, empty: they do not know
  until?: string | null // after this time, it goes on without the answer
  skipped?: boolean // nobody has answered
  given?: boolean // that the server has done by itself, before the first step of the AI
  earlier?: boolean // from an earlier question of the conversation
  compared?: { id: string; version: string; of?: string } | null // the other version of the source code, and the ID of the chosen one
}
/** Lines of the source code: from `line` to `end` */
export interface CodePlace { path: string; line: number; end: number; function: string }
/** A condition of the source code, which the server has calculated on the recording at `at_ns`. `code` is empty for who may not see it. */
export interface LogicCheck extends CodePlace {
  code: string
  formula: string // the same with signals, empty: the recording does not have it
  state: 'true' | 'false' | 'unclear' | 'unknown'
  why: string // of unknown
  signals: string[]
  values: { signal: string; name: string; value: string }[]
  at_ns: number
  ranges: TimeRange[] // when it is true, around this moment
}
/** Where a cause is. design: everything works as it was meant */
export type CauseArea = 'software' | 'calibration' | 'vehicle' | 'bus' | 'design'
/** The source code of a control unit, in one version. `skipped`: why files were left out, and how many */
/** `home`: the workspace where it was imported. `shared_with`: others that can use the whole project, only for who can edit it */
export interface CodeVersion { id: string; home: { id: string; name: string }; can_edit: boolean; shared_with: { id: string; name: string }[]; project: string; version: string; files: number; lines: number; functions: number; size_bytes: number; skipped: Record<string, number>; by: string; created_at: string }
/** A repository on GitHub or Bitbucket, to choose from. `folder`: of the link. `files`: names of the source files directly in a folder, whose path is '' for the repository itself. `skipped`: why files are not listed. `modules`: folders that are repositories of their own (submodules) */
export interface CodeRepository { address: string; ref: string; commit: string; project: string; version: string; folder: string; folders: CodeFolder[]; skipped: Record<string, number>; modules: CodeModule[] }
/** `commit`: that the repository uses. `why`: it cannot be read, or empty. `needs_token`: another token can perhaps read it */
export interface CodeModule { path: string; commit: string; address: string; why: string; needs_token: boolean }
/** For a submodule that the token of the repository cannot read */
export interface CodeToken { address: string; token: string }
export interface CodeFolder { path: string; files: string[] }
/** `writes`: something that was looked for gets a value there. `similar`: names that were searched instead of a wanted one */
export interface CodeFound { places: { path: string; line: number; function: string; writes: boolean; lines: { line: number; text: string }[] }[]; more: number; similar: Record<string, string[]> }
export interface CodeFile { path: string; text: string; functions: { name: string; line: number; end: number }[] }
/** A line with a name. `kind`: only of a definition */
export interface CodeUse { path: string; line: number; text: string; function: string; writes: boolean; kind: '' | 'function' | 'constant' | 'variable' | 'type' }
/** Between two versions. Without `path` it is gone, without `old_path` new. `names`: in the lines that are different, `value`: of a constant */
export interface CodeChange { kind: 'changed' | 'added' | 'removed'; what: 'function' | 'constant' | 'file'; name: string; path: string; line: number; old_path: string; old_line: number; value: string; old_value: string; added: number; removed: number; names: string[] }
export interface CodeDifferenceLine { mark: ' ' | '-' | '+'; old: number | null; new: number | null; text: string }
/** A variable of the code is a signal: in one file or function, or everywhere. people: somebody has said it, code: the code says it at `place`, name: it has the same name */
export interface CodeLink { id: string | null; name: string; path: string; function: string; signal: string | null; signal_name: string; group: string; how: 'people' | 'code' | 'name'; place: string; by: string }
/** What a name in the code is. `within`: the function or the file where it has this meaning, or nothing: everywhere */
export interface CodeName { definitions: CodeUse[]; uses: CodeUse[]; more: boolean; within: string }
/** A search for events in this recording. */
export interface EventSearch { conditions: { signal: string; operator: Operator; value: number }[]; match: 'all' | 'any'; least_ns: number }
/** Something that one click does. */
export type Offer = { title: string } & (
  | { kind: 'signals'; signals: string[]; start_ns?: number; end_ns?: number }
  | ({ kind: 'events' } & EventSearch)
  | { kind: 'bookmark'; start_ns: number; end_ns: number }
  | { kind: 'formula'; formula: string; unit: string; inputs: Record<string, string> })
/** How a cause and its effect go together. `met`: effects at whose beginning it was there. `alone`: how often it was there without the effect */
export type TestedState = 'fits' | 'starts' | 'partly' | 'always' | 'no' | 'never'
/** Which of both began first, if this is clear. together: too close for the bus to tell. mixed: not the same each time. */
export type TestedOrder = 'before' | 'together' | 'after' | 'mixed' | ''
export interface TestedCause { state: TestedState; order: TestedOrder; cause: string; effect: string; effects: number; met: number; causes: number; alone: number; during: number; share: number; begins_ns: number | null; missed: TimeRange[] }
/** `test`: the step that has tested it, and `tested`: what it says. Empty: it was not tested */
export interface Cause { title: string; why: string; likelihood: 'high' | 'medium' | 'low'; evidence: string[]; test?: string; tested?: TestedState | ''; order?: TestedOrder; area?: CauseArea | ''; places?: { path: string; line: number }[] }
export interface Advice { kind: 'fix' | 'test'; text: string; why: string; evidence: string[] }
export type SetterState = 'can' | 'unknown' | 'unchecked' | 'out' | 'other'
/** Every place of the source code that sets something, and whether it can have done it at a moment. `more`: places that were not looked at */
export interface Setters { name: string; value: string; at_ns: number; more: number; places: { path: string; line: number; end: number; function: string; code: string; sets: string; state: SetterState; why: string; checks: LogicCheck[] }[] }
export type RuleState = 'fits' | 'differs' | 'untested' | 'unknown'
/** Conditions, as in the code or as a requirement wants them, and `seen`, what was recorded with them, compared over the whole time. more: recorded against the rule, less: missing in the recording. `total`: all differences, of which the longest are listed. `short`: so short that a delay can explain them */
export interface Rule {
  state: RuleState; origin: 'code' | 'requirement' | 'before' | ''; seen: string; match: 'all' | 'any'; checks: (CodePlace & { code: string; formula: string; why: string; signals: string[] })[]
  delay_ns: number; same_ns: number; different_ns: number; unknown_ns: number; expected: number; recorded: number; short: number; total: number
  differences: (TimeRange & { kind: 'more' | 'less'; values: { signal: string; name: string; value: string }[] })[]
}
/** A requirement of the knowledge, and whether the recording meets it. `when` empty: it always applies. `must` empty: it cannot be checked */
export interface RequirementCheck {
  id: string; text: string; entry: string; title: string; part: number; when: string; must: string
  standing?: Standing
  state: 'met' | 'not_met' | 'untested' | 'unknown'; why: string; signals: string[]; delay_ns: number; applied: number; short: number; total: number; different_ns: number; unknown_ns: number; start_ns: number; end_ns: number
  times: { start_ns: number; end_ns: number; values: { signal: string; name: string; value: string }[] }[]
  step?: string // of an answer: which one has checked it
}
export interface AnalysisResult { requirements?: RequirementCheck[]; summary: string; causes: Cause[]; advice: Advice[]; offers: Offer[]; open: string[]; assumed?: string[]; domain?: string | null; logic?: LogicCheck[]; setters?: Setters | null; rule?: Rule | null; learned?: Lesson[]; said?: string; unproved?: string[] } // unproved: numbers and names that are in no step
/** One version of the source code that a question has used. `folder`: with several of them, the paths of its files begin with it */
export interface AnalysisCode { id: string; project: string; version: string; folder?: string }
/** code.hidden: why this user cannot see it, or nothing. `corrects`: the server has found something wrong in a first answer */
export interface Analysis extends AnalysisRow { beside?: { letter: string; filename: string | null }[]; tags: string[]; where: string; code: (AnalysisCode & { others?: AnalysisCode[]; hidden: string }) | null; error: string | null; steps: AnalysisStep[]; most_steps: number; corrects?: boolean; result: AnalysisResult | null; ruled_out: Record<number, { by: string; note: string; at: string }>; case: { id: string; title: string } | null; cause: number | null }

/** Answers of the assistant whose recording was deleted. */
export interface KeptRow { id: string; question: string; begins: string; filename: string; by: string; mine: boolean; created_at: string; outcome: Outcome; outdated: boolean; tags: string[]; summary: string }
export interface KeptList { rows: KeptRow[]; total: number; counts: Partial<Record<Outcome, number>>; days: number } // days: how long they stay, 0: no limit
export interface KeptSignal { id: string; short: string; name: string; unit: string; group: string; source: string; value_table: Record<string, string> | null }
export interface KeptAnalysis extends Analysis {
  outcome: Outcome
  recording: { id: string; filename: string; format: string; start_time_ns: string | null; duration_ns: number | null }
  start_ns: number | null // what the user looked at
  end_ns: number | null
  signals: KeptSignal[]
  outdated: boolean
  kept_at: string
  again: { id: string; filename: string } | null // the same file, uploaded again
}

/** The knowledge of a workspace at a glance. */
export interface KnowledgeOverview {
  counts: Partial<Record<KnowledgeKind, number>>
  most: number // entries that a workspace can have
  letters: number // of all entries together
  most_letters: number
  proved: number // cases that have the steps which prove them
  answers: number // of the assistant, whose recording is still there
  start: KnowledgeEntry[]
  back: KnowledgeEntry[] // the problem came back after the fix of these cases
  frequent: { entry: KnowledgeEntry; recordings: number; last_at: string }[]
  lessons: KnowledgeEntry[]
  learned: { analysis_id: string; number: number; kind: 'rule' | 'term'; title: string; text: string; domain: string | null; question: string }[] // proposed by the assistant, nobody has decided yet
  learned_total: number
  unread: KnowledgeEntry[] // cases whose text nobody has checked
  unread_total: number
  waiting: { id: string; measurement_id: string; filename: string; question: string; by: string; created_at: string; expires_at: string | null }[]
  waiting_total: number
  archived: number
  archived_open: number
  solved: number // answers that people have checked: a cause was right, or all were wrong
  named: number // in how many of them the assistant had named the cause
}
/** `after`: goes on with the conversation of this question, and with its settings */
/** When the assistant asks the user back. first: until the problem is clear */
export type AskBackMode = 'needed' | 'first' | 'never'
export interface AnalysisInput { after?: string; question: string; where: string; asking?: AskBackMode; skill?: string; tickets?: string[]; code?: string; more_code?: string[]; tags: string[]; signals: string[]; beside?: { id: string; letter: string; offset_ns: number }[]; start_ns?: number; end_ns?: number }
export type Match =
  | { status: 'found'; how: 'same' | 'link'; signal: MatchedSignal }
  | { status: 'question'; suggestions: MatchedSignal[]; likely?: boolean }
  | { status: 'none'; reason: string }
export interface SignalLink { id: string; name: string; group: string; source: string; other_name: string; other_group: string; other_source: string; states: Record<string, string> }
export interface HitQuery extends EventQuery { values: string[]; most: number }
export type HitValues = { id: string; problem: string } | {
  id: string
  problem?: undefined
  value_table: Record<string, string> | null
  min: number | null // of the whole recording
  max: number | null
  mean: number | null
  at: (number | null)[] // at the start of each event
  lows: (number | null)[] // and during it
  highs: (number | null)[]
}
export interface HitList extends EventList { longest_ns: number; values: HitValues[] }
export interface SavedSearch { id: string; name: string; updated_at: string }

/** Frames with the same fault. Those close together are one entry, and the largest 100 are listed. */
export interface Faults { frames: number; count: number; list: (TimeRange & { count: number })[] }
/** The CAN controller of the logger was not in its normal state. */
export interface ControllerState extends TimeRange {
  state: 'unknown' | 'warning' | 'passive' | 'bus_off'
  count: number // reports in a row
  tx_errors: number | null // the highest
  rx_errors: number | null
  code: number | null // of the driver, only in BLF files
  chip_state: number | null
}
/** null: a rate that was calculated from the length of the frames */
export interface BitTiming { rate: number; sample_point: number | null; clock_mhz: number | null; prescaler: number | null; quanta: number | null }
export interface BusChannel {
  channel: number
  frames: number
  timing: { nominal: BitTiming | null; data: BitTiming | null; other_frames: number } // from the log. other_frames: those with another one
  measured: number // frames whose length the logger measured
  busy_ns: number[] | null // per window, time of those frames
  slow_bits: number[] // of all others, sent at the nominal bit rate
  fast_bits: number[] | null // sent at the data bit rate, null without CAN FD
  silence_count: number
  silences: TimeRange[]
  errors: Omit<Faults, 'list'> & {
    list: (Faults['list'][number] & {
      types: { type: string; count: number }[] // most frequent first, only those the logger recorded
      ids: { can_id: number; extended: boolean; count: number; name: string | null }[]
    })[]
  }
  states: { count: number; list: ControllerState[] }
  never_sent: (Cycle & { can_id: number; extended: boolean; name: string })[] | null // in the DBC, but not in the recording. null: no DBC
}
/** What is checked in the frames of a message, or in a PDU. */
export interface Checked {
  counters: { signal: string; byte: number; bit: number; length: number; low: number; high: number; per: string | null; unchecked: number; stuck: Faults; jumps: Faults; lost: Faults; gaps: Faults }[] // all of them are signals of the DBC. lost: it skips the frames that are missing. gaps: after a gap in time it goes on at another value
  checksums: ({ signal: string; byte: number; size: number; name: string; formula: string | null; given: boolean; from_file: boolean; per: string | null; unchecked: number; checked: number; wrong: Faults } & Protected)[] // formula: how it is calculated, null when each value of the multiplexer has another one. given: by the user. from_file: by the end-to-end protection in an ARXML file. checked: frames. per: the multiplexer, when each of its values is checked on its own. unchecked: how many of them cannot be
  dead_counters: string[] // counters of the DBC that never change
  unknown_counters: { signal: string; reason: 'type' | 'short' | 'few' }[] // in the DBC, but they cannot be checked
  unknown_checksums: string[]
  bad_formulas: { signal: string; reason: string; from_file: boolean }[] // given by the user or the file, but they do not fit the message
  misfits: { signal: string; algorithm: string; values: Record<string, string> }[] // what the file says about a checksum, when only something else fits the frames
  invalid: InvalidSignal[]
}
/** A PDU in containers, checked with its frames in all of them. */
export interface BusPdu extends Checked {
  channel: number
  name: string
  containers: { can_id: number; extended: boolean }[]
  count: number
  first_ns: number
  last_ns: number
  cycle_ns: number | null
}
/** From the DBC. fixed: the message is always sent in this cycle. fast_ns: some are sent faster while something is active. */
interface Cycle { cycle_ns: number | null; fast_ns: number | null; fixed: boolean }
export interface BusMessage extends Checked {
  channel: number
  can_id: number
  extended: boolean
  name: string | null
  count: number
  first_ns: number
  last_ns: number
  cycle_ns: number | null // null: not sent in a fixed cycle
  jitter_ns: number | null
  lengths: { bytes: number; count: number; first_ns: number }[]
  expected: Cycle & { length: number | null } | null // null: no DBC has this message
  shortest_ns: number | null
  longest: TimeRange | null
  gap_counts: number[] // one for each of the limits
  gaps: (TimeRange & { missing: number })[] // the longest 100
  starts_late: boolean
  stops_early: boolean
}
export interface InvalidSignal {
  signal: string
  unit: string
  min: number | null
  max: number | null
  frames: number
  always: boolean // never valid, then nothing is listed
  count: number
  list: (TimeRange & { value: number | null; reason: 'named' | 'not available' | 'error' | 'range' | 'not a number'; text: string | null })[]
}
export interface BusHealth {
  status: 'ready'
  duration_ns: number
  window_ns: number
  limits: number[] // missing frames in a row that can be chosen as the limit
  channels: BusChannel[]
  messages: BusMessage[]
  pdus: BusPdu[]
}

/** A request with the response of one ECU. The numbers of identifiers are places in `Diagnostics.ids`. */
export interface DiagnosticRow extends TimeRange {
  request_id: number | null
  response_id: number | null
  sid: number
  service: string
  asked: string
  answered: string
  asked_data: string | null // hexadecimal, the first 64 bytes of the message
  asked_length: number | null // of all its bytes
  answered_data: string | null
  answered_length: number | null
  numbers: string // "0xF190 0xF40C": of the identifiers and routines, whose names are in the texts
  state: 'positive' | 'negative' | 'pending' | 'silent' | 'none' | 'alone' | 'refused' // silent: no answer wanted. alone: a response without a request. refused: not given to the ECU
  refused: string | null // why
  after_ns: number | null
  pending: number // how often the ECU has asked for more time
  problem: string | null
}
export interface Diagnostics {
  status: 'ready'
  ids: Pick<Identifier, 'channel' | 'can_id' | 'extended'>[]
  links: [request: number | null, response: number | null][]
  until_ns: number | null // where the list ends, when there were too many messages
  encrypted: boolean // there is also DoIP that nobody can read
  rows: DiagnosticRow[]
  status_bits: string[] // their names, the lowest bit first
  dtcs: Dtc[]
  more_dtcs: boolean // there are more than fit into a result
}
/** What is new about a DTC. `missing`: not in the response, although it was asked for these status bits. `group`: one was cleared, and it is not known whether the DTC belongs to it. */
export interface DtcEntry { row: number; at_ns: number; kind: 'read' | 'missing' | 'cleared' | 'group'; status: number | null; group: string | null }
/** Everything that the recording says about one trouble code of an ECU. */
export interface Dtc {
  ecu: number // place in `Diagnostics.ids`
  memory: string | null // null: the usual one
  number: number
  text: string
  name: string // from a file of the user, or empty
  first_status: number
  changes: number
  clears: number
  cleared_ns: number | null // the last time
  back_ns: number | null // when it had a fault again after that
  fault: boolean // at any time
  unasked: number // later lists for other status bits
  records: number[] // rows with snapshots and extended data
  left_out: number // entries that are not in the history, after the first one
  history: DtcEntry[]
}
/** An ECU in a description file, or a variant of one. */
export interface NamesLayer {
  name: string
  title: string
  ids: number[] // see ecuNumber. Empty: the file does not say them
  base: string // of a variant: the name of the ECU
  dids: number
  dtcs: number
}
/** A file of the user with names and units for the diagnostics: CSV, or a description of ECUs (ODX or CDD), which has layers. */
export interface NamesFile { id: string; filename: string; dids: number; dtcs: number; ecus: number[]; format: string; layers: NamesLayer[]; unread: number; created_at: string }
/** From where the names in a message are. */
export interface NamesSource { file: string; layer: string }
export interface UsedNames {
  id: string
  filename: string
  same_as: string | null // the recording because of which it is used automatically
  format: string
  layers: NamesLayer[]
  choices: Record<string, string> // number of an ECU: name of a layer, or empty for none
}
export interface DiagnosticField { name: string; value: string; first: number; length: number; children: DiagnosticField[] }
export interface DiagnosticMessage {
  data: string // hexadecimal, only the beginning of long flash data
  length: number
  fields: DiagnosticField[]
  problem: string | null
  note: string | null // what only a file with names could tell
}

export interface Frame {
  frame: number
  t_ns: number
  channel: number
  can_id: number
  extended: boolean
  fd: boolean
  brs: boolean
  esi: boolean
  remote: boolean
  error: boolean
  error_type: string | null
  error_place: string | null
  rx: boolean
  dlc: number
  data: string
  previous: string | null // data of the frame before with the same ID, and the same multiplexer value
  page: string | null // only to tell the values of a multiplexer apart
  multiplexer: string | null // its name and value
  pdus: ContainedPdu[] | null // of a container
  pdu: { container: string; first: number; length: number } | null // the row is only a part of a container, in fixed position
  name: string | null
  sender: string | null // the ECU, from the DBC
  comment: string | null // from the DBC
  cycle_ns: number | null // since the frame before with the same ID
  gap_ns?: number | null // since the frame before in the trace
  j1939: { pgn: number; source: number; destination: number | null } | null
  route: string | null // of a frame on Ethernet: from where to where it goes
}

/** A PDU in the data of a container. Without a name: the ARXML file has no PDU with this ID. */
export interface ContainedPdu { name: string | null; header: number | null; first: number; length: number }

export type TraceColumn = 'time' | 'gap' | 'cycle' | 'channel' | 'id' | 'name' | 'direction' | 'type' | 'dlc' | 'length' | 'data'
/** null: in the order of the recording. */
export type TraceSort = { by: TraceColumn; down: boolean } | null

export interface DecodedValue {
  name: string
  value: number
  raw: string
  unit: string
  text: string | null
  place: [byte: number, lowestBit: number, bits: number][] // least significant part first
  pdu: number | null // which of `Frame.pdus`
}

export interface TraceFilter {
  channel: number | null
  direction: 'rx' | 'tx' | null
  errorsOnly: boolean
  search: string
  messages: MessageChoice
  data: string // only frames with these bytes, see pattern.ts
  changed: '' | 'data' | 'values' // only frames unlike the one before. values: not only a counter or a CRC
}

/** `rows`: the first and last one of each part, as the trace shows them. null: all */
export interface FramesExport { format: 'csv' | 'blf' | 'asc'; rows: [number, number][] | null; start_ns: number | null; end_ns: number | null; zone_minutes: number }

/** Only these messages, or all but these. The keys are those of `Identifier`. */
export type MessageChoice = { hide: boolean; keys: string[] } | null

export interface Identifier {
  key: string
  channel: number
  can_id: number
  extended: boolean
  name: string | null
  source_address: number | null
  frame_count: number
  pdus: string[] // that a container can have
}

export interface Database {
  id: string
  filename: string
  message_count: number
  has_j1939: boolean
  clusters: { name: string; bus: number; messages: number }[] // the buses of an ARXML or KCD file. Empty: a DBC or SYM file, which is for CAN
  created_at: string
}

/** One bus of a database file. That of a DBC file has no name. */
export interface DatabaseBus { id: string; cluster: string }

export interface DatabaseMessageHead {
  number: number // finds the message again in its file
  name: string
  id: number | null // of a PDU in containers the ID in its header, if it has one
  extended: boolean
  containers: string[] // the frames that can carry this PDU. Empty for a message
}

export interface DatabaseMessageRow extends DatabaseMessageHead { length: number; cycle_ms: number | null; senders: string; receivers: string[]; signals: string[] }

export interface DatabaseSignal {
  name: string
  multiplexer: string | null
  start: number
  length: number
  byte_order: string
  type: 'signed' | 'unsigned' | 'float'
  factor: number
  offset: number
  minimum: number | null
  maximum: number | null
  unit: string | null
  initial: number | string | null
  values: Record<string, string>
  receivers: string | null
  comment: string | null
}

export interface DatabaseMessage extends DatabaseMessageHead {
  length: number
  fd: boolean
  cycle_ms: number | null
  repetition: number | null // FlexRay: sent in every so many cycles
  send_type: string | null
  senders: string | null
  protection: string | null
  comment: string | null
  signals: DatabaseSignal[]
}

type DatabaseValue = boolean | number | string | null
/** breaks: with the other file, values are wrong or missing. check: names, units, texts or times are not the same */
export type Importance = 'breaks' | 'check' | 'harmless'
export interface DatabaseChange { what: string; before: DatabaseValue; after: DatabaseValue; level: Importance; note: string | null }
interface Difference<T> {
  status: 'added' | 'removed' | 'changed'
  before: T | null
  after: T | null
  changes: DatabaseChange[]
  level: Importance
  sure: boolean // false: probably the same with another name
}
export type SignalDifference = Difference<string> & { receivers: string[]; moved: string | null } // the message that has it in the other file
export type MessageDifference = Difference<DatabaseMessageHead> & { signals: SignalDifference[]; notes: string[]; senders: string[]; receivers: string[] // the nodes of either file
  by_hand: boolean // somebody has put the two together
  alike: number | null // 0 to 1, of messages with another name. Without signals it is not known
}
/** A message of the other file. `partner` is the one that it is compared with now, and `current` says that it is the one that was asked for. */
export interface SimilarMessage extends DatabaseMessageHead { alike: number | null; shared: number; partner: string | null; current: boolean }
/** Who has looked at a difference, and what people say about it. The frontend chooses the keys. */
export interface ReviewMark { key: string; by: string; at: string }
export interface ReviewComment extends ReviewMark { id: string; text: string; can_delete: boolean }
export interface ComparisonReview { marks: ReviewMark[]; comments: ReviewComment[] }
export interface ReviewedFiles { before: string; after: string; before_cluster: string; after_cluster: string; node: string }
/** Pairs of message numbers, as text: 3-5.8-9 */
export interface PairsByHand { joined: string; apart: string }
export type ComparedFiles = Omit<ReviewedFiles, 'node'> & PairsByHand
/** Two files that people work through together. */
export interface KeptComparison extends ComparedFiles {
  id: string
  before_name: string
  after_name: string
  reviewed: number // for all nodes together
  comments: number
  updated_by: string
  updated_at: string
  live: string[] // names of the people in a session
  can_delete: boolean
}
export interface DatabaseComparison { unread_before: number; unread_after: number; same: number; differences: MessageDifference[]; nodes: DatabaseNode[] }
/** How many messages of both files a node has: all, those that it sends, and those that it receives.
 * `before` is its name in the old file, when that was another one. */
export interface DatabaseNode { name: string; before: string | null; sure: boolean; messages: number; senders: number; receivers: number }

/** One bus in two files. A name is null when only the other file has this bus. All numbers are messages. */
export type BusComparison = { bus: number; before: string | null; after: string | null } & Record<'messages' | 'same' | MessageDifference['status'] | Importance, number>

/** A signal that the workspace uses, and that has another name in the second file or is gone. */
export interface LostSignal {
  message: string
  signal: string
  new_message: string | null
  new_signal: string | null
  sure: boolean
  places: { kind: 'display' | 'check' | 'vehicle'; name: string }[]
}

/** What one file reads in the frames of a message. */
export interface ReadValues { minimum: number; maximum: number; mean: number; outside: number | null } // outside of its limits, 0 to 1
export interface ReadSignal {
  before_name: string
  after_name: string
  same: boolean
  unit: string | null
  after_unit: string | null // not the same: one cannot be converted into the other
  before: ReadValues | null // null: no frame has this signal
  after: ReadValues | null
  curve: { seconds: number[]; before: (number | null)[]; after: (number | null)[] } | null
}
export interface DatabaseValues { channel: number; channels: { channel: number; name: string }[]; known: Record<FitSide, boolean>; frames: number; used: number; signals: ReadSignal[] }

type FitSide = 'before' | 'after'
interface FitOfFile { identifiers: number; frames: number; signs: number }
/** Which of two files describes a recording better. */
export interface DatabaseFit {
  channel: number
  channels: { channel: number; name: string }[]
  identifiers: number
  frames: number
  before: FitOfFile
  after: FitOfFile
  fits: FitSide | null // null: it is not clear
  signs: { message: string; id: number; extended: boolean; what: 'id' | 'length' | 'cycle_ms'; recorded: number | null; before: number | null; after: number | null; fits: FitSide }[]
}

export interface Attachment {
  id: string
  database_id: string
  filename: string
  can_channel: number
  cluster: string // of an ARXML file, otherwise empty
  j1939: boolean
  matched_messages: number
  message_count: number
  warnings: string[]
  same_as: string | null // attached by itself, as in this recording
}

/** How many of the identifiers of a channel are in one bus of a file */
export interface DatabaseOnChannel {
  database_id: string
  cluster: string
  channel: number
  known: number
  identifiers: number // of the channel
}

export interface SuggestedDatabase extends DatabaseOnChannel {
  filename: string
  channel_name: string
  attached: boolean // there already
  used_in: string | null // the last recording that had this file
  same: { database_id: string; cluster: string; filename: string }[] // other files that fit just as well
}

/** Another version of an attached file, that fits better or is newer */
export interface BetterDatabase {
  attachment_id: string
  database_id: string
  cluster: string
  filename: string
  created_at: string
  channel: number
  more: number // IDs that only this one knows
  corrected: number // messages whose length or cycle time is right only here. Both 0: as good
}

export interface FittingDatabases {
  complete: boolean // false: some files were not read yet, so ask again
  fits: DatabaseOnChannel[]
  suggested: SuggestedDatabase[]
  replacements: BetterDatabase[]
}

export interface CanChannel {
  channel: number
  name: string
  identifiers: number
  frames: number
}
