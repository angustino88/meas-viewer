/** The report of the administrators with invented people, workspaces and numbers. A new tool has nothing to show there. */
const GB = 1e9
const DAY = 86_400_000

export function report(days = 30) {
  const now = Date.now()
  const ago = (n) => new Date(now - n * DAY).toISOString()
  const date = (n) => ago(n).slice(0, 10)
  // Name, role, used GB, last sign-in in days
  const people = [
    ['Ann Example', 'admin', 6.2, 0], ['Bob Example', 'user', 0.4, 1], ['Carla Weber', 'user', 34, 2], ['David Kim', 'user', 82, 0], ['Elena Rossi', 'user', 32, 5],
    ['Farid Haddad', 'user', 9.1, 3], ['Grace Lee', 'user', 9, 130], ['Henrik Olsen', 'user', 15, 9],
  ].map(([name, role, gb, seen], i) => ({ id: `p${i}`, name, username: `${name.split(' ')[0].toLowerCase()}@example.com`, role, fixed: i === 0, active: true, workspaces: 1 + (i % 3), used_bytes: gb * GB, last_login_at: ago(seen) }))
  // Name, owner, recordings, GB, uploads, members, last used in days
  const workspaces = [
    ['Steering ECU', 3, 124, 82, 74, 4, 0], ['Powertrain', 2, 58, 34, 58, 3, 1], ['Battery ageing', 4, 41, 21, 41, 2, 2], ['Winter tests', 7, 27, 15, 3, 0, 9], ['ADAS drives', 4, 22, 11, 10, 5, 0],
    ['Noise and vibration', 6, 19, 9, 0, 1, 40], ['Test drives', 0, 12, 6.2, 12, 1, 0], ['HIL regression', 5, 33, 5, 99, 2, 1], ['Old prototypes', 5, 4, 4.1, 0, 0, 71], ['Snow days', 1, 1, 0.4, 1, 1, 3],
  ].map(([name, owner, recordings, gb, uploads, members, used], i) => ({
    id: `w${i}`, name, role: 'owner', mine: owner === 0, owner: people[owner].name, first: false, recordings, size_bytes: gb * GB, members, owner_id: people[owner].id, owner_username: people[owner].username,
    uploads, created_at: ago(200 - i), last_used_at: ago(used), trashed_at: null, gone_at: null,
  }))
  const total = workspaces.reduce((n, w) => n + w.size_bytes, 0)
  const recordings = workspaces.reduce((n, w) => n + w.recordings, 0)
  const wave = (n, a) => Math.abs(Math.sin(n * 1.7 + a))
  const free = (n) => [0, 6].includes(new Date(now - n * DAY).getUTCDay())
  const all = Array.from({ length: days }, (_, i) => days - 1 - i)
  const history = all.map((n) => ({ day: date(n), uploads: free(n) ? 0 : Math.round(6 + 14 * wave(n, 0)), recordings: Math.round(recordings * (1 - n / 130)), size_bytes: total * (1 - n / 110 + 0.012 * wave(n, 2)) }))
  const numbers = (questions) => ({ questions, failed: Math.round(questions / 40), uncounted: 0, prompt_tokens: questions * 7400, answer_tokens: questions * 310, seconds: questions * 3.4 })
  const ai = {
    since: date(days - 1),
    history: all.map((n) => ({ day: date(n), ...numbers(free(n) ? 0 : Math.round(2 + 9 * wave(n, 1))) })),
    uses: [['find', 71], ['search', 38], ['vehicle', 24]].map(([kind, n]) => ({ kind, model: 'example-model', ...numbers(n) })),
    people: Object.fromEntries([[3, 52], [2, 34], [4, 27], [0, 14], [7, 6]].map(([i, n]) => [people[i].id, numbers(n)])),
    suggestions: { name: { kept: 214, changed: 19 }, memory: { kept: 96, changed: 3 }, ai: { kept: 41, changed: 9 } },
  }
  return {
    days, ai, since: date(90), history, disk_total: 500 * GB, disk_free: 292 * GB, disk_warn_percent: 80, disk_block_percent: 90, trash_bytes: 1.3 * GB, quota_bytes: 100 * GB,
    nobody_recordings: 0, nobody_bytes: 0, workspaces, people,
  }
}
