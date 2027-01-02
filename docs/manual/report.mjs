/** The report of the administrators with invented people, workspaces and numbers. A new tool has nothing to show there. */
const GB = 1e9
const DAY = 86_400_000

export function report(days = 30) {
  const now = Date.now()
  const ago = (n) => new Date(now - n * DAY).toISOString()
  const date = (n) => ago(n).slice(0, 10)
  const LIMITS = { admin: 100, member: 50, visitor: 5 }
  // Name, role, used GB, last sign-in in days
  const people = [
    ['Ann Example', 'admin', 6.2, 0], ['Bob Example', 'member', 0.4, 1], ['Carla Weber', 'member', 34, 2], ['David Kim', 'member', 44, 0], ['Elena Rossi', 'member', 32, 5],
    ['Farid Haddad', 'member', 9.1, 3], ['Grace Lee', 'member', 9, 130], ['Henrik Olsen', 'member', 15, 9], ['Ines Costa', 'visitor', 1.2, 0], ['Jonas Brandt', 'visitor', 4.3, 1],
  ].map(([name, role, gb, seen], i) => ({ id: `p${i}`, name, username: `${name.split(' ')[0].toLowerCase()}@example.com`, role, fixed: i === 0, active: true, workspaces: role === 'visitor' ? 1 : 1 + (i % 3), used_bytes: gb * GB, quota_bytes: LIMITS[role] * GB, last_login_at: ago(seen) }))
  // Name, owner, recordings, GB, uploads, members, last used in days, databases
  const workspaces = [
    ['Steering ECU', 3, 124, 44, 74, 4, 0, 6], ['Powertrain', 2, 58, 34, 58, 3, 1, 4], ['Battery ageing', 4, 41, 21, 41, 2, 2, 2], ['Winter tests', 7, 27, 15, 3, 0, 9, 1], ['ADAS drives', 4, 22, 11, 10, 5, 0, 8],
    ['Noise and vibration', 6, 19, 9, 0, 1, 40, 0], ['Test drives', 0, 12, 6.2, 12, 1, 0, 3], ['HIL regression', 5, 33, 5, 99, 2, 1, 5], ['Old prototypes', 5, 4, 4.1, 0, 0, 71, 0], ['Snow days', 1, 1, 0.4, 1, 1, 3, 2],
  ].map(([name, owner, recordings, gb, uploads, members, used, databases], i) => ({
    id: `w${i}`, name, role: 'owner', mine: owner === 0, owner: people[owner].name, first: false, recordings, databases, size_bytes: gb * GB, members, as_admin: false, owner_id: people[owner].id, owner_username: people[owner].username,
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
    uses: [['find', 71], ['search', 38], ['vehicle', 24]].map(([kind, n]) => ({ kind, model: 'example-model', ...numbers(n) })),
    people: Object.fromEntries([[3, 52], [2, 34], [4, 27], [0, 14], [7, 6]].map(([i, n]) => [people[i].id, numbers(n)])),
    suggestions: { name: { kept: 214, changed: 19 }, memory: { kept: 96, changed: 3 }, ai: { kept: 41, changed: 9 } },
  }
  return {
    days, ai, times: times(days), since: date(90), history, together, disk_total: 500 * GB, disk_free: 292 * GB, disk_warn_percent: 80, disk_block_percent: 90, trash_bytes: 1.3 * GB,
    nobody_recordings: 0, nobody_bytes: 0, workspaces, people,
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
    const role = i % 97 === 5 ? 'admin' : i % 3 ? 'member' : 'visitor'
    const quota = { admin: 100, member: 50, visitor: 5 }[role] * GB
    return {
      id: `m${i}`, name: `${a} ${b}`, username: `${a}.${b}${i}@example.com`.toLowerCase(), role, fixed: false, active: i % 211 !== 7, workspaces: role === 'visitor' ? 1 : 1 + (i % 3),
      used_bytes: quota * (((i * 37) % 100) / 108), quota_bytes: quota, last_login_at: new Date(Date.now() - ((i * 13) % 120) * DAY).toISOString(),
    }
  })
  return { ...result, people: [...result.people, ...more] }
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
  const use = (kind, model, part) => ({ kind, model, failed: 0, uncounted: 0, seconds: 1, ...Object.fromEntries(['questions', 'prompt_tokens', 'answer_tokens'].map((key) => [key, Math.round(sum(key) * part)])) })
  return { days, since: history[0].day, history, uses: [use('assistant', 'example-model-large', 0.85), use('find', 'example-model-large', 0.1), use('vehicle', 'example-model-small', 0.05)] }
}

/** What Ann finds behind the bell. */
export function notifications() {
  const ago = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString()
  const one = (id, topic, title, text, minutes, read) => ({ id, topic, title, text, link: '#/', at: ago(minutes), read })
  return {
    unread: 2,
    items: [
      one('1', 'membership', 'Ines Costa wants to become a member', 'Brake tests of the new prototype, about 20 GB in two weeks.', 4, false),
      one('2', 'workspaces', 'Grace Lee asks for access to “Test drives”', 'To open city.blf.', 95, false),
      one('3', 'workspaces', 'Bob Example shares “Winter drives” with you', 'You can view everything in this workspace.', 1500, true),
      one('4', 'feedback', 'There is an answer to your request #12: The export of two signals stops', '', 4500, true),
    ],
    mail: { address: 'ann@example.com', topics: { membership: true, workspaces: true, feedback: true } },
  }
}

/** Two visitors who ask for the membership. */
export function membershipRequests() {
  const ago = (n) => new Date(Date.now() - n * DAY).toISOString()
  return [
    { id: '1', user_id: 'p9', name: 'Jonas Brandt', username: 'jonas@example.com', created_at: ago(2), reason: 'I need the recordings of the battery team.', before: null },
    { id: '2', user_id: 'p8', name: 'Ines Costa', username: 'ines@example.com', created_at: ago(1), reason: 'Brake tests of the new prototype, about 20 GB in two weeks.\nI want to share them with my team.', before: { state: 'declined', answer: 'Please say how much storage you need.', at: ago(4), by: 'Ann Example' } },
  ]
}

/** A server on which the backup has failed, and the disk is nearly full. */
export function serverState() {
  const ago = (minutes) => new Date(Date.now() - minutes * 60_000).toISOString()
  const part = (part, state, text, at = null, since = null) => ({ part, state, text, at, since })
  return {
    parts: [
      part('heavy', 'good', 'Jobs: 1 running, 0 waiting.'), part('light', 'good', 'Jobs: 0 running, 0 waiting.'),
      part('clock', 'good', 'Cleanup and e-mails start in time.', ago(0)), part('redis', 'good', 'Answers.'), part('database', 'good', '46 of 200 connections are used.'),
      part('disk', 'warning', '84% used. Deleted recordings go at once.'),
      part('backup', 'bad', 'The bucket for the backups cannot be read. See: docker compose logs backup', ago(1_900), ago(460)),
      part('assistant', 'good', 'Works on questions.', ago(0)), part('models', 'good', 'Answers.'),
    ],
    failed: [{ id: 'j1', kind: 'ingest', error: 'The file ends in the middle of a frame.', at: ago(95), measurement_id: 'm1', filename: 'winter_test_07.blf' }],
  }
}
