import { create } from 'zustand'

export type SearchMode = 'words' | 'wildcards' | 'regex'
export interface SearchOptions { mode: SearchMode; matchCase: boolean; comments: boolean }

const KEY = 'search'
const MODES: SearchMode[] = ['words', 'wildcards', 'regex']

function saved(): SearchOptions {
  let old: Partial<SearchOptions> | null = null
  try { old = JSON.parse(localStorage.getItem(KEY) ?? 'null') } catch { /* storage not available, or damaged */ }
  return { mode: MODES.find((m) => m === old?.mode) ?? 'words', matchCase: old?.matchCase === true, comments: old?.comments === true }
}

/** How the signal list and Ctrl K search. The options are those of the Symbol Explorer in CANape. */
export const useSearchOptions = create<SearchOptions>()(() => saved())

export function setSearchOptions(change: Partial<SearchOptions>) {
  useSearchOptions.setState(change)
  try { localStorage.setItem(KEY, JSON.stringify(useSearchOptions.getState())) } catch { /* storage not available */ }
}

/** `context` is where the signal belongs: group, source, unit. */
export interface Searched { name: string; context?: string; comment?: string }
export interface Search {
  empty: boolean // nothing typed: everything matches
  error: string | null // why the regular expression is not valid. Nothing matches then.
  wildcards?: boolean // typed as a regular expression, but understood as wildcards
  test: (item: Searched) => boolean
  anywhere?: Search // the same wildcards without a fixed start and end, for when nothing fits
}

/**
 * As in CANape: "cyc" is contained, "cyc*" starts and "*cyc" ends the name. With a "?", which is
 * one character, the end stays open: "c?c" only starts the name. Spaces next to a "*" mean nothing.
 */
function fromWildcards(typed: string, anywhere = false): string {
  const text = typed.replace(/\s*\*\s*/g, '*')
  if (!/[*?]/.test(text)) return escape(text)
  const inner = text.replace(/^\*+|\*+$/g, '').split('').map((c) => (c === '*' ? '.*' : c === '?' ? '.' : escape(c))).join('')
  if (anywhere) return inner
  return `${text.startsWith('*') ? '' : '^'}${inner}${text.endsWith('*') || text.includes('?') ? '' : '$'}`
}
/** The same search with a "*" on both sides of every wildcard, so that it is found anywhere in the name. */
export function openEnds(text: string, mode: SearchMode): string {
  const open = (w: string) => `*${w.replace(/^\*+|\*+$/g, '')}*`
  return mode === 'words' ? text.trim().split(/\s+/).map((w) => (/[*?]/.test(w) ? open(w) : w)).join(' ') : open(text.trim())
}
const escape = (text: string) => text.replace(/[\\^$.*+?()[\]{}|/-]/g, '\\$&')

/** No regular expression starts with "*" or "?", so "*Dem*" can only mean wildcards. Unless other signs say that it is a regular expression with a mistake. */
const meansWildcards = (text: string) => /^[*?]/.test(text) && !/[\\^$+()[\]{}|]/.test(text)

/**
 * Words match anywhere in the name or its context, in any order. A word with "*" or "?" is a wildcard for the name. The other modes only look at the name, so that it
 * has a clear start and end. The comment is searched too when the user wants it.
 */
export function createSearch(text: string, options: SearchOptions): Search {
  const search = compile(text, options, false)
  const fixed = search.wildcards || (options.mode !== 'regex' && /[*?]/.test(text))
  return fixed && !search.error ? { ...search, anywhere: compile(text, options, true) } : search
}

function compile(text: string, { mode, matchCase, comments }: SearchOptions, anywhere: boolean): Search {
  if (!text.trim()) return { empty: true, error: null, test: () => true }
  if (mode === 'words') {
    const fold = (s: string) => (matchCase ? s : s.toLowerCase())
    const typed = text.split(/\s+/).filter(Boolean)
    const words = typed.filter((w) => !/[*?]/.test(w)).map(fold)
    const patterns = typed.filter((w) => /[*?]/.test(w)).map((w) => new RegExp(fromWildcards(w, anywhere), matchCase ? 's' : 'is'))
    return {
      empty: false, error: null,
      test: ({ name, context = '', comment = '' }) => {
        const all = fold(`${context} ${name} ${comments ? comment : ''}`)
        return words.every((w) => all.includes(w)) && patterns.every((p) => p.test(name) || (comments && p.test(comment)))
      },
    }
  }
  const typed = text.trim()
  const wildcards = mode === 'regex' && meansWildcards(typed)
  try {
    const pattern = mode === 'regex' && !wildcards ? new RegExp(text, matchCase ? '' : 'i')
      : new RegExp(fromWildcards(wildcards ? typed.replaceAll('.*', '*') : typed, anywhere), matchCase ? 's' : 'is')
    return { empty: false, error: null, wildcards, test: ({ name, comment }) => pattern.test(name) || (comments && !!comment && pattern.test(comment)) }
  } catch (error) {
    // "Invalid regular expression: /(/i: Unterminated group"
    const reason = (error as Error).message.split(': ').at(-1)
    const help = reason === 'Nothing to repeat' ? '. For any text, write .* instead of *' : ''
    return { empty: false, error: `Not a valid regular expression: ${reason}${help}`, test: () => false }
  }
}
