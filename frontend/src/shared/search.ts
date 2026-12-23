import { create } from 'zustand'

const KEY = 'search-regex'
const saved = () => { try { return localStorage.getItem(KEY) === '1' } catch { return false /* storage not available */ } }

/** Whether the searches for signals take a regular expression instead of words. */
export const useRegex = create<{ regex: boolean; toggle: () => void }>()((set, get) => ({
  regex: saved(),
  toggle: () => {
    const regex = !get().regex
    set({ regex })
    try { localStorage.setItem(KEY, regex ? '1' : '0') } catch { /* storage not available */ }
  },
}))

export interface Search {
  empty: boolean // nothing typed: everything matches
  error: string | null // why the regular expression is not valid. Nothing matches then.
  test: (name: string, context?: string) => boolean
}

/**
 * Words match anywhere in the name or its context (group, source, unit), in any order. A regular expression only
 * looks at the name, so that ^ and $ mean its start and its end. Neither cares about upper and lower case.
 */
export function createSearch(text: string, regex: boolean): Search {
  if (!text.trim()) return { empty: true, error: null, test: () => true }
  if (!regex) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean)
    return {
      empty: false, error: null,
      test: (name, context = '') => { const all = `${context} ${name}`.toLowerCase(); return words.every((w) => all.includes(w)) },
    }
  }
  try {
    const pattern = new RegExp(text, 'i')
    return { empty: false, error: null, test: (name) => pattern.test(name) }
  } catch (error) {
    // "Invalid regular expression: /(/i: Unterminated group"
    return { empty: false, error: `Not a valid regular expression: ${(error as Error).message.split(': ').at(-1)}`, test: () => false }
  }
}
