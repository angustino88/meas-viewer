/** The report of the administrators with invented people, workspaces and numbers. A new tool has nothing to show there. */
const GB = 1e9
const DAY = 86_400_000

export function report(days = 30) {
  const now = Date.now()
  const ago = (n) => new Date(now - n * DAY).toISOString()
  const date = (n) => ago(n).slice(0, 10)
  // Name, what it does, cost center, limit in GB, managers
  const teams = [['Vehicle dynamics', 'Brakes, steering and driver assistance', '4711', 200, [0]], ['Powertrain', 'Engines and gearboxes', '4802', 200, [2]], ['Battery', 'Ageing and charging of high-voltage batteries', '5120', 50, [6]]]
  // Name, team, used GB in My workspace, last sign-in in days
  const people = [
    ['Ann Example', 0, 0.8, 0], ['Bob Example', 0, 0.4, 1], ['Carla Weber', 1, 2.1, 2], ['David Kim', 0, 1.6, 0], ['Elena Rossi', 2, 0, 5],
    ['Farid Haddad', 1, 0.9, 3], ['Grace Lee', 2, 0, 130], ['Henrik Olsen', 1, 0, 9], ['Ines Costa', null, 1.2, 0], ['Jonas Brandt', null, 4.3, 1],
  ].map(([name, team, gb, seen], i) => ({ id: `p${i}`, name, username: `${name.split(' ')[0].toLowerCase()}@example.com`, role: i === 0 ? 'admin' : team === null ? 'visitor' : 'member', fixed: i === 0, active: true, team_id: team === null ? null : `t${team}`, team: teams[team]?.[0] ?? null, manager: teams.some((x) => x[4].includes(i)), used_bytes: gb * GB, quota_bytes: 5 * GB, last_login_at: ago(seen) }))
  // Name, team, recordings, GB, uploads, chosen people, last used in days, databases, what the whole team can do
  const workspaces = [
    ['Steering ECU', 0, 124, 44, 74, 2, 0, 6, 'edit'], ['Gearbox', 1, 58, 34, 58, 0, 1, 4, 'edit'], ['Battery ageing', 2, 41, 42, 41, 2, 2, 2, 'view'], ['Winter tests', 1, 27, 15, 3, 0, 9, 1, 'edit'], ['ADAS drives', 0, 22, 11, 10, 5, 0, 8, 'none'],
    ['Noise and vibration', 1, 19, 9, 0, 1, 40, 0, 'none'], ['Test drives', 0, 12, 6.2, 12, 0, 0, 3, 'edit'], ['HIL regression', 1, 33, 5, 99, 2, 1, 5, 'edit'], ['Old prototypes', 1, 4, 4.1, 0, 0, 71, 0, 'view'], ['Snow days', 0, 1, 0.4, 1, 1, 3, 2, 'none'],
  ].map(([name, team, recordings, gb, uploads, members, used, databases, team_access], i) => ({
    id: `w${i}`, name, role: 'owner', mine: false, owner: teams[team][0], team_id: `t${team}`, team_access, recordings, databases, size_bytes: gb * GB, members, as_admin: team !== 0, owner_username: '',
    uploads, created_at: ago(200 - i), last_used_at: ago(used), trashed_at: null, gone_at: null,
  }))
  const total = workspaces.reduce((n, w) => n + w.size_bytes, 0)
  const recordings = workspaces.reduce((n, w) => n + w.recordings, 0)
  const wave = (n, a) => Math.abs(Math.sin(n * 1.7 + a))
  const free = (n) => [0, 6].includes(new Date(now - n * DAY).getUTCDay())
  const all = Array.from({ length: days }, (_, i) => days - 1 - i)
  const history = all.map((n) => ({ day: date(n), uploads: free(n) ? 0 : Math.round(6 + 14 * wave(n, 0)), recordings: Math.round(recordings * (1 - n / 130)), size_bytes: total * (1 - n / 110 + 0.012 * wave(n, 2)) }))
  // A server that has just begun to count them would have fewer days, so all are there.
  const together = {
    since: date(days - 1),
    history: all.map((n) => ({ day: date(n), people: free(n) ? Math.round(wave(n, 3)) : Math.round(9 + 14 * wave(n, 3)), at: `${date(n)}T0${7 + (n % 3)}:${1 + (n % 5)}0:00Z` })),
  }
  const numbers = (questions) => ({ questions, failed: Math.round(questions / 40), uncounted: 0, prompt_tokens: questions * 7400, answer_tokens: questions * 310, seconds: questions * 3.4 })
  const ai = {
    since: date(days - 1),
    history: all.map((n) => ({ day: date(n), ...numbers(free(n) ? 0 : Math.round(2 + 9 * wave(n, 1))) })),
    uses: [['find', 71], ['search', 38], ['vehicle', 24]].map(([kind, n]) => ({ kind, model: 'example-model', token: 'server', ...numbers(n) })),
    people: Object.fromEntries([[3, 52], [2, 34], [4, 27], [0, 14], [7, 6]].map(([i, n]) => [people[i].id, numbers(n)])),
    suggestions: { name: { kept: 214, changed: 19 }, memory: { kept: 96, changed: 3 }, ai: { kept: 41, changed: 9 } },
  }
  return {
    days, ai, times: times(days), since: date(90), history, together, disk_total: 500 * GB, disk_free: 292 * GB, disk_warn_percent: 80, disk_block_percent: 90, trash_bytes: 1.3 * GB,
    nobody_recordings: 0, nobody_bytes: 0, workspaces, people,
    teams: teams.map(([name, about, cost_center, gb, managers], i) => {
      const own = workspaces.filter((w) => w.team_id === `t${i}`)
      return { id: `t${i}`, name, about, cost_center, managers: managers.map((x) => people[x].name), people: people.filter((p) => p.team_id === `t${i}`).length, workspaces: own.length, used_bytes: own.reduce((n, w) => n + w.size_bytes, 0), quota_bytes: gb * GB, created_at: ago(200 - i) }
    }),
  }
}

/** How long invented files took. The numbers fit together: seconds are bytes by speed. */
function times(days) {
  const at = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString()
  const MB = 1e6
  // Format, files, GB, MB/s of the upload, MB/s of reading or null, seconds of reading, longest, groups, seconds for a group
  const formats = [['asc', 12, 6.1, 84, 38, 13.4, 41, 18, 2.1], ['blf', 168, 214, 91, 52, 24.5, 98, 240, 3.4], ['mf4', 121, 163, 88, null, 1.8, 6.2, 310, 5.7], ['zip', 4, 9.6, 93, null, 21, 38, 0, 0]]
    .map(([format, files, gb, up, read, seconds, longest, prepared, each]) => ({
      format, files, size_bytes: gb * GB, uploads: files, upload_bytes: gb * GB, upload_seconds: (gb * GB) / (up * MB), wait_seconds: files * 2.6, read_seconds: files * seconds, read_longest: longest,
      whole_bytes: read ? gb * GB : 0, whole_seconds: read ? (gb * GB) / (read * MB) : 0, prepared, prepare_seconds: prepared * each,
    }))
  const history = Array.from({ length: days }, (_, i) => days - 1 - i).map((n) => {
    const day = new Date(Date.now() - n * DAY)
    const files = [0, 6].includes(day.getUTCDay()) ? 0 : 11
    const bytes = files * 1.3 * GB
    return {
      day: day.toISOString().slice(0, 10), files, size_bytes: bytes, uploads: files, upload_bytes: bytes, upload_seconds: bytes / ((82 + 14 * Math.sin(n * 1.3)) * MB), wait_seconds: files * 2.6, read_seconds: files * 14, read_longest: 98,
      whole_bytes: bytes / 2, whole_seconds: bytes / 2 / ((50 + 5 * Math.sin(n * 2.1)) * MB), prepared: files, prepare_seconds: files * 4,
    }
  })
  const file = ([filename, workspace, format, gb, upload_seconds, wait_seconds, read_seconds, prepare_seconds], minutes) => ({ id: `${filename}${minutes}`, at: at(minutes), filename, workspace, format, size_bytes: gb * GB, upload_seconds, wait_seconds, read_seconds, prepare_seconds })
  const big = ['endurance_run.blf', 'Powertrain', 'blf', 5, 55, 1.2, 98, 14]
  const cold = ['cold_start.blf', 'Winter tests', 'blf', 3.2, 36, 41, 61, null]
  const latest = [['steering_12.mf4', 'Steering ECU', 'mf4', 1.9, 21, 0.4, 1.6, 7.2], big, ['city.blf', 'Test drives', 'blf', 0.4, 4.6, 0.3, 7.9, 2.2], ['battery_cycle.mf4', 'Battery ageing', 'mf4', 2.6, 29, 0.6, 2.4, null], cold]
  return {
    since: new Date(Date.now() - 90 * DAY).toISOString().slice(0, 10), history, formats, latest: latest.map((x, i) => file(x, 12 + i * 47)),
    slowest: [big, cold, latest[3], latest[0], latest[2]].map((x, i) => file(x, 60 + i * 300)),
  }
}

/** Many people, for the list of people. */
export function manyPeople(count = 1248) {
  const first = ['Ada', 'Ben', 'Clara', 'Dario', 'Emma', 'Felix', 'Hana', 'Ivan', 'Julia', 'Kofi', 'Lena', 'Milan', 'Nora', 'Omar', 'Paula', 'Quinn', 'Rosa', 'Sven', 'Tara', 'Uma']
  const last = ['Abbott', 'Becker', 'Costa', 'Diaz', 'Eriksen', 'Fischer', 'Garcia', 'Haas', 'Ito', 'Jansen', 'Keller', 'Lopez', 'Moreau']
  const result = report()
  const more = Array.from({ length: count - result.people.length }, (_, i) => {
    const [a, b] = [first[i % first.length], last[(i * 7) % last.length]]
    const team = i % 3 ? result.teams[i % 7 % 3] : null
    const role = i % 97 === 5 ? 'admin' : team ? 'member' : 'visitor'
    const quota = 5 * GB
    return {
      id: `m${i}`, name: `${a} ${b}`, username: `${a}.${b}${i}@example.com`.toLowerCase(), role, fixed: false, active: i % 211 !== 7, team_id: team?.id ?? null, team: team?.name ?? null, manager: false,
      used_bytes: quota * (((i * 37) % 100) / 108), quota_bytes: quota, last_login_at: new Date(Date.now() - ((i * 13) % 120) * DAY).toISOString(),
    }
  })
  const people = [...result.people, ...more]
  return { ...result, people, teams: result.teams.map((x) => ({ ...x, people: people.filter((p) => p.team_id === x.id).length })) }
}

/** What somebody has used with an own token. Work days only, and always the same numbers. */
export function ownUsage() {
  const days = 30
  const history = Array.from({ length: days }, (_, i) => days - 1 - i).flatMap((ago) => {
    const at = new Date(Date.now() - ago * DAY)
    if (ago && [0, 6].includes(at.getUTCDay())) return []
    const questions = 6 + ((ago * 7) % 23)
    return [{ day: at.toISOString().slice(0, 10), questions, failed: 0, uncounted: 0, prompt_tokens: questions * 14_200, answer_tokens: questions * 910, seconds: questions * 8 }]
  })
  const sum = (key) => history.reduce((n, x) => n + x[key], 0)
  const use = (kind, model, part) => ({ kind, model, token: 'own', failed: 0, uncounted: 0, seconds: 1, ...Object.fromEntries(['questions', 'prompt_tokens', 'answer_tokens'].map((key) => [key, Math.round(sum(key) * part)])) })
  return { days, since: history[0].day, history, uses: [use('assistant', 'example-model-large', 0.85), use('find', 'example-model-large', 0.1), use('vehicle', 'example-model-small', 0.05)] }
}

/** What Ann finds behind the bell. */
export function notifications() {
  const ago = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString()
  const one = (id, topic, title, text, minutes, read) => ({ id, topic, title, text, link: '#/', at: ago(minutes), read })
  return {
    unread: 2,
    items: [
      one('1', 'teams', 'Ines Costa requests to join Vehicle dynamics', 'Brake tests of the new prototype, about 20 GB in two weeks.', 4, false),
      one('2', 'workspaces', 'Grace Lee requests access to “Test drives”', 'To open city.blf.', 95, false),
      one('3', 'workspaces', 'Bob Example shares “Winter drives” with you', 'You can view everything in this workspace.', 1500, true),
      one('4', 'feedback', 'There is an answer to your request #12: The export of two signals stops', '', 4500, true),
    ],
    mail: { address: 'ann@example.com', topics: { teams: true, workspaces: true, feedback: true } },
  }
}

const day = (n) => new Date(Date.now() - n * DAY).toISOString()

/** Two people who want to create a team. */
export const newTeams = () => [
  { id: '1', name: 'Jonas Brandt', username: 'jonas@example.com', created_at: day(2), reason: '', from_team: null, amount: null, team: { name: 'Battery tests', about: 'We test the cells of the new battery.', cost_center: '5120' } },
  { id: '2', name: 'Ines Costa', username: 'ines@example.com', created_at: day(1), reason: '', from_team: null, amount: null, team: { name: 'Prototypes', about: 'Brake tests of the new prototype, and its first drives', cost_center: '4830' } },
]

/** More people for the team of Ann, and two who want to join it. */
export function fullTeam(team, more = {}) {
  const person = (id, name, last, more) => ({ user_id: id, name, username: `${name.split(' ')[0].toLowerCase()}@example.com`, role: 'member', since: day(90 - last), last_login_at: day(last), proxy: null, ...more })
  const ask = (id, name, days, reason, from_team = null) => ({ id, name, username: `${name.split(' ')[0].toLowerCase()}@example.com`, created_at: day(days), reason, from_team, team: null, amount: null })
  const [ann, ...others] = team.people
  return {
    ...team, used_bytes: 61.6e9, recordings: 159, workspaces: 7,
    people: [
      { ...ann, since: day(120), proxy: { user_id: 'p3', name: 'David Kim', first_day: day(1).slice(0, 10), last_day: day(-10).slice(0, 10) } },
      person('p10', 'Lena Fischer', 1, { role: 'manager' }), ...others, person('p3', 'David Kim', 0), person('p11', 'Omar Haas', 6),
    ],
    waiting: [
      ask('r1', 'Jonas Brandt', 2, 'I work on the brakes of the new prototype, and need the winter drives.'),
      ask('r2', 'Farid Haddad', 1, 'I move to the steering group next month.', 'Powertrain'),
      ...(more.costs ? [{ ...ask('r3', 'David Kim', 0, 'Comparing the ABS faults of all winter drives.'), amount: 50e6 }] : []),
    ],
    answered: [{ id: 'a1', name: 'Omar Haas', amount: null, state: 'approved', answer: '', by: 'David Kim', for_: 'Ann Example', at: day(3) }],
    ...more,
  }
}

// ------------------------------------------------------------------ what the teams pay, in millionths of a euro

const EURO = 1e6
/** The first day of a month, so many months ago. The pictures show the last one, because this one may have just begun. */
const monthAgo = (n) => { const now = new Date(); return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - n, 1)).toISOString().slice(0, 10) }
const workDays = (month) => Array.from({ length: 28 }, (_, i) => `${month.slice(0, 8)}${String(i + 1).padStart(2, '0')}`).filter((x) => ![0, 6].includes(new Date(x).getUTCDay()))
const sumOf = (rows) => rows.reduce((n, x) => n + x.amount, 0)
const line = (part, text, euros) => ({ part, text, amount: Math.round(euros * EURO) })

/** What the team of Ann has to pay. The cost of each day adds up to the line of the AI. */
export function withCosts(team) {
  const month = monthAgo(1), days = workDays(month)
  const parts = days.map((_, i) => 4 + ((i * 7) % 11)), all = parts.reduce((a, b) => a + b, 0)
  const ai_days = days.map((day, i) => ({ day, cost: Math.round((212.4 * EURO * parts[i]) / all) }))
  const used = [68.2, 54.1, 18.4, 50, 21.7]
  const lines = [line('people', '5 people, €25.00 each', 125), line('ai', 'example-model: 61,200,000 tokens sent, 1,920,000 received', 212.4), line('storage', 'Peak usage 62 GB, 500 GB included', 0), line('service', 'Decoder for the ABS of a supplier (feedback #31)', 200)]
  const total = sumOf(lines)
  return {
    most: 900 * EURO, most_ai: 50 * EURO, currency: 'EUR',
    costs: { month, lines, total, forecast: total + 21.3 * EURO, ai_days, people: Object.fromEntries(team.people.map((x, i) => [x.user_id, { used: Math.round(used[i] * EURO), limit: (i < 2 ? 100 : 50) * EURO }])) },
    services: [{ id: 's1', text: 'Import of 300 recordings from your file server', amount: 90 * EURO, feedback: 48, state: 'waiting', answer: '', created_at: day(1), decided_at: null, decided_by: null, decided_for: null }],
    bills: [bill('b1', 2, 'Vehicle dynamics', '4711', [line('people', '4 people, €25.00 each', 100), line('ai', 'example-model: 52,400,000 tokens sent, 1,510,000 received', 179.85), line('storage', 'Peak usage 55 GB, 400 GB included', 0), line('service', 'Training for new members', 120)]),
      bill('b2', 3, 'Vehicle dynamics', '4700', [line('people', '4 people, €25.00 each', 100), line('ai', 'example-model: 40,100,000 tokens sent, 1,230,000 received', 138.75), line('storage', 'Peak usage 48 GB, 400 GB included', 0)], { state: 'charged' })],
  }
}

/** Of a month that is over. The time for objections ends in a few days. */
function bill(id, ago, name, cost_center, lines, more = {}) {
  const charged = more.state === 'charged'
  return {
    id, month: monthAgo(ago), name, cost_center, lines, total: sumOf(lines), state: 'open', object_until: day(-4).slice(0, 10), can_object: !charged, can_charge: false, created_at: `${monthAgo(ago - 1)}T00:20:00Z`,
    charged_at: charged ? `${monthAgo(ago - 1).slice(0, 8)}09T09:10:00Z` : null, charged_by: charged ? 'Ann Example' : null, objections: [], ...more,
  }
}

/** All teams in this month, for the administrators */
export function allCosts() {
  const team = (id, name, cost_center, used, people, ai, storage, service, most) => ({ id, name, cost_center, used, people, costs: { people: people * 25 * EURO, ai: ai * EURO, storage: storage * EURO, service: service * EURO }, total: Math.round((people * 25 + ai + storage + service) * EURO), most: most && most * EURO })
  return {
    currency: 'EUR', month: monthAgo(1), billed: [2, 3, 4].map(monthAgo),
    teams: [
      team('t2', 'Battery', '5100', 'team', 9, 0, 30, 0, 500), team('t3', 'Chassis', '4830', 'server', 4, 48.2, 0, 0, null),
      team('t1', 'Powertrain', '4802', 'own', 11, 0, 0, 120, 450), team('t0', 'Vehicle dynamics', '4711', 'server', 5, 212.4, 0, 200, 900),
    ],
    services: [{ id: 's1', team_id: 't0', team: 'Vehicle dynamics', text: 'Import of 300 recordings from your file server', amount: 90 * EURO, created_at: day(1) }],
  }
}

/** The bills of all teams. One manager objects, and the others can be charged. */
export function allBills(month) {
  const ago = [2, 3, 4].find((n) => monthAgo(n) === month)
  const over = ago > 2 ? { state: 'charged' } : { object_until: day(2).slice(0, 10), can_object: false, can_charge: true }
  const objection = { text: 'Lisa Novak left the team in the month before. Please bill 10 people only.', by: 'Karim Saad', at: day(3), answer: '', answered_by: null, answered_at: null }
  const one = (id, name, center, people, ai, more = {}) => bill(`${id}${ago}`, ago, name, center, [line('people', `${people} people, €25.00 each`, people * 25), ...(ai ? [line('ai', 'example-model: 12,400,000 tokens sent, 380,000 received', ai)] : []), line('storage', `Peak usage ${people * 14} GB, ${people * 100} GB included`, 0)], { ...over, ...more })
  return [one('c', 'Battery', '5100', 8, 0), one('d', 'Chassis', '4830', 4, 42.9), one('e', 'Powertrain', '4802', 11, 0, ago > 2 ? {} : { can_charge: false, objections: [objection] }), one('f', 'Vehicle dynamics', '4711', 4, 179.85)]
}

/** The price list, with other prices from the next month on */
export const prices = (more = {}) => ({
  currency: 'EUR', active: true, next_month: monthAgo(-1), next: null, unpriced: null,
  now: { month: monthAgo(3), person: 25 * EURO, person_bytes: 100e9, storage: 0.1 * EURO },
  models: [{ model: 'example-model', sent: 3 * EURO, received: 15 * EURO }, { model: 'example-model-small', sent: 0.25 * EURO, received: 1.25 * EURO }], ...more,
})

/** A server on which the backup has failed, and the disk is nearly full. */
export function serverState() {
  const ago = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString()
  const part = (part, state, text, at = null, since = null) => ({ part, state, text, at, since })
  return {
    parts: [
      part('heavy', 'good', 'Jobs: 1 running, 0 waiting.'), part('light', 'good', 'Jobs: 0 running, 0 waiting.'),
      part('clock', 'good', 'Cleanup and e-mails start in time.', ago(0)), part('redis', 'good', 'Answers.'), part('database', 'good', '46 of 200 connections are used.'),
      part('disk', 'warning', '84% used. Deleted recordings are removed immediately.'),
      part('backup', 'bad', 'The bucket for the backups cannot be read. See: docker compose logs backup', ago(1_900), ago(460)),
      part('assistant', 'good', 'Works on questions.', ago(0)), part('models', 'good', 'Answers.'),
    ],
    failed: [{ id: 'j1', kind: 'ingest', error: 'The file ends in the middle of a frame.', at: ago(95), measurement_id: 'm1', filename: 'winter_test_07.blf' }],
  }
}
