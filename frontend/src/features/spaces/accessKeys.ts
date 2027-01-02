import type { AccessKey } from '../../api/types'

/** The file is in `frontend/public`, so that each PC can get it from this server. */
export const PROGRAM = 'meadas_upload.py'
export const LASTS = { 30: '30 days', 90: '90 days', 365: '1 year' } as const
const SOON = 14 * 86_400_000 // the same as SOON in services/access_keys.py

export const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

/** Why a key needs a look, or how long it still works. */
export function stateOf({ expires_at, works }: Pick<AccessKey, 'expires_at' | 'works'>, now = Date.now()): { text: string; tone: 'bad' | 'soon' | 'good' } {
  const end = new Date(expires_at).getTime()
  if (end <= now) return { text: `Expired on ${date(expires_at)}`, tone: 'bad' }
  if (!works) return { text: 'Does not work: who made it cannot edit this workspace, or is not a member any more', tone: 'bad' }
  return { text: `Until ${date(expires_at)}`, tone: end - now < SOON ? 'soon' : 'good' }
}

export type System = 'windows' | 'linux'
export const SYSTEMS: Record<System, string> = { windows: 'Windows', linux: 'Linux, macOS' }
/** Most likely the same as on the PC of the person. */
export const systemOf = (browser: string): System => (/windows/i.test(browser) ? 'windows' : 'linux')

/** What to type on the other PC. Without the key itself, so that it is only copied on purpose. */
export const commandsFor = (system: System, origin: string) => ({
  key: system === 'windows' ? '$env:MEADAS_KEY = "<your key>"' : 'export MEADAS_KEY="<your key>"',
  upload: `${system === 'windows' ? 'python' : 'python3'} ${PROGRAM} ${origin} drive.mf4`,
})
