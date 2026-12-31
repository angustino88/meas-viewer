import { api } from '../api/client'

/**
 * What a user has set for all recordings. The server keeps it, so that it is the same on every PC. The browser has a
 * copy, which is read when the page starts and used when the server cannot be reached.
 */
export type SettingKey = 'assistant-asks' | 'signal-styles' | 'trace-columns' | 'bus-missing-frames' | 'search' | 'ai-where' | 'grid' | 'assistant-tags' | 'assistant-code' | 'table-columns' | 'column-widths' | 'code-repositories' | 'code-beside'
const KEYS: SettingKey[] = ['assistant-asks', 'signal-styles', 'trace-columns', 'bus-missing-frames', 'search', 'ai-where', 'grid', 'assistant-tags', 'assistant-code', 'table-columns', 'column-widths', 'code-repositories', 'code-beside']
const OWNER = 'settings-user' // whose copy it is
const SOON = 1000
const AGAIN = 15_000

const read = (key: string): string | null => { try { return localStorage.getItem(key) } catch { return null /* storage not available */ } }
const write = (key: string, text: string | null) => {
  try { if (text === null) localStorage.removeItem(key); else localStorage.setItem(key, text) } catch { /* storage full or not available */ }
}
/** The copy of this browser. It can be damaged or missing, so the caller checks what it gets. */
export function readSetting(key: SettingKey): unknown {
  try { return JSON.parse(read(key) ?? 'null') } catch { return null }
}

const changed = new Map<SettingKey, (() => void)[]>()
/** `apply` reads the setting again: another PC has changed it, or somebody else has signed in. */
export const onSetting = (key: SettingKey, apply: () => void) => { changed.set(key, [...(changed.get(key) ?? []), apply]) }

const unsent = new Map<SettingKey, unknown>()
let timer: ReturnType<typeof setTimeout> | undefined
let signedIn = false

export function saveSetting(key: SettingKey, value: unknown) {
  write(key, JSON.stringify(value))
  unsent.set(key, value)
  later(SOON)
}
function later(wait: number) {
  if (!signedIn) return
  clearTimeout(timer)
  timer = setTimeout(() => void sendSettings(), wait)
}

export async function sendSettings(keepalive = false) {
  clearTimeout(timer)
  await Promise.all([...unsent].map(async ([key, value]) => {
    unsent.delete(key)
    try {
      await api.saveSetting(key, value, keepalive)
    } catch {
      if (!unsent.has(key)) unsent.set(key, value) // unless it was changed again meanwhile
      later(AGAIN)
    }
  }))
}

/** Takes over what the server has. What only this browser has goes to the server, if it is of the same user. */
export async function loadSettings(user: string): Promise<void> {
  const ours = [null, user].includes(read(OWNER)) // null: from the time before the server had them
  let server: Record<string, unknown> = {}
  try {
    server = await api.settings()
  } catch (error) {
    if (ours) throw error // the copy is used
  }
  signedIn = true
  for (const key of KEYS) {
    const copy = read(key)
    if (unsent.has(key)) continue // newer than what the server has said
    if (Object.hasOwn(server, key)) {
      const text = JSON.stringify(server[key])
      if (text === copy) continue
      write(key, text)
    } else if (copy === null) continue
    else if (ours) { unsent.set(key, readSetting(key)); continue } else write(key, null)
    changed.get(key)?.forEach((apply) => apply())
  }
  write(OWNER, user)
  if (unsent.size) later(SOON)
}

/** Before somebody else can sign in. */
export async function leaveSettings() {
  await sendSettings()
  unsent.clear()
  signedIn = false
  clearTimeout(timer)
}
