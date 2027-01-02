/** Requests of invented people for the pictures of the feedback. They are not in the tool, else its number would be in every picture. */
const DAY = 86_400_000

const ROWS = [
  // Kind, title, state, who, sent before days, comments, and what only administrators see
  ['bug', 'The export stops at 80%', 'active', 'Bob Example', 2, 2, { priority: 'high', assigned_to: 'Ann Example', waiting: true }],
  ['support', 'Which DBC file fits to the new steering ECU?', 'new', 'David Kim', 0, 0],
  ['feature', 'Show the position of the car on a map', 'new', 'Elena Rossi', 3, 0],
  ['bug', 'The picture of the graph has no legend in the dark theme', 'new', 'Grace Lee', 1, 0, { priority: 'high' }],
  ['feature', 'Send me a message when a check finds something', 'planned', 'Bob Example', 12, 1, { assigned_to: 'Ann Example' }],
  ['improvement', 'Remember the width of the signal list', 'planned', 'Henrik Olsen', 20, 0, { priority: 'low' }],
  ['improvement', 'More colors for the curves', 'active', 'Carla Weber', 9, 3, { assigned_to: 'Carla Weber' }],
  ['improvement', 'Sort the bookmarks by time', 'done', 'Bob Example', 30, 1, { assigned_to: 'Ann Example' }],
  ['support', 'How do I share a workspace?', 'done', 'Farid Haddad', 24, 2, { assigned_to: 'Carla Weber' }],
  ['bug', 'Trace jumps to the start after a search', 'done', 'David Kim', 41, 4, { assigned_to: 'Ann Example' }],
  ['feature', 'Open recordings of other tools without an upload', 'declined', 'Elena Rossi', 50, 1],
]

/** Answers what the pages ask about feedback. With `person`, the one who is signed in is this user, else an administrator. `picture` is what the first request shows. */
export async function requests(page, person, picture) {
  const ago = (days) => new Date(Date.now() - days * DAY - 3_600_000).toISOString()
  const rows = ROWS.map(([kind, title, state, by, days, comments, more], i) => ({
    id: String(i).padStart(32, '0'), number: [21, 24, 20, 23, 14, 11, 16, 5, 8, 4, 2][i], kind, title, state, by, mine: by === person, unseen: by === person && i === 0, comments, created_at: ago(days), updated_at: ago(days / 2),
    priority: 'normal', assigned_to: null, assigned_to_id: more?.assigned_to ?? null, waiting: false, ...more,
  }))
  const first = {
    ...rows[0], text: 'I have exported four signals of vehicle.blf as CSV. The bar stops at 80%, and nothing is saved.\nI expected a file.', page: '#/', pictures: ['1'], about: 'Version of 2026-01-15 08:30 UTC. Mozilla/5.0 (Windows NT 10.0; Win64; x64) Firefox/140.0', can_delete: true,
    said: [
      { id: '1', by: 'Ann Example', text: 'Thank you. Does it also happen with only one signal?', at: ago(1.5), pictures: [] },
      { id: '2', by: 'Bob Example', text: 'No, one signal works. With two or more it stops.', at: ago(1), pictures: [] },
    ],
  }
  const answers = {
    '/feedback/news': { answers: person ? 1 : 0, board: person ? null : rows.filter((x) => x.state === 'new' || x.waiting).length },
    '/feedback': rows.filter((x) => x.mine),
    '/admin/feedback': { rows, older: 0, administrators: ['Ann Example', 'Carla Weber'].map((name) => ({ id: name, name })) },
    [`/feedback/${first.number}`]: first,
  }
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
    if (person && path === '/auth/me') return route.fulfill({ json: { user: { id: 'bob', name: person, username: 'bob@example.com', role: 'member', team: { id: 'team', name: 'Powertrain' }, features: ['workspaces', 'share', 'keep', 'ai'], signals: null } } })
    if (path.includes('/pictures/')) return route.fulfill({ contentType: 'image/png', body: picture })
    return answers[path] ? route.fulfill({ json: answers[path] }) : route.fallback()
  })
  return rows
}
