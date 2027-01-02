import type { ServerPart } from '../../api/types'

/** The parts of the server as people know them, see backend/app/services/server_state.py. */
export const PARTS: Record<string, string> = {
  heavy: 'Reading recordings', light: 'Preparing signals', clock: 'Clock', redis: 'Queue', database: 'Database',
  disk: 'Disk', backup: 'Backup', assistant: 'AI Assistant', models: 'Search in the knowledge',
}

export const STATES = { good: 'Works', warning: 'To look at', bad: 'Does not work', off: 'Not set up' }

/** What a job does, for the list of those that have failed. */
export const JOBS: Record<string, string> = {
  ingest: 'Read the file', unpack: 'Unpack the ZIP file', video: 'Convert the video', change: 'Write the changed log', convert: 'Convert signals',
  decode: 'Decode a message', compute: 'Computed signal', uds: 'Signals of diagnostics', bus: 'Bus health', diagnostics: 'Diagnostics', check: 'Automatic checks', delete: 'Delete the recording',
}

const WORST = ['bad', 'warning', 'off', 'good']
/** What needs a look comes first. The others keep the order of the server. */
export const sortParts = (parts: ServerPart[]) => [...parts].sort((a, b) => WORST.indexOf(a.state) - WORST.indexOf(b.state))

export function summary(parts: ServerPart[]): { tone: 'good' | 'warning' | 'bad'; text: string } {
  const count = (state: ServerPart['state']) => parts.filter((x) => x.state === state).length
  const bad = count('bad')
  const look = count('warning')
  if (bad) return { tone: 'bad', text: `${bad === 1 ? 'One part' : `${bad} parts`} of the server ${bad === 1 ? 'does' : 'do'} not work.` }
  if (look) return { tone: 'warning', text: `The server works, but ${look === 1 ? 'one part needs' : `${look} parts need`} a look.` }
  return { tone: 'good', text: 'The server works.' }
}
