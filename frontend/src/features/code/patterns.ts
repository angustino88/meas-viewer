// Patterns that say which files of a repository are imported: *.xml, test, libs/common or src/**/gen. As in an editor, one without a / fits to a file or a folder anywhere.

const cache = new Map<string, RegExp>()
function regex(pattern: string): RegExp {
  let found = cache.get(pattern)
  if (!found) {
    const text = pattern.replace(/\/+$/, ''), whole = text.includes('/')
    const body = text.replace(/^\/+/, '').split(/(\*\*\/|\*\*|\*|\?)/).map((x) => (x === '**/' ? '(?:.*/)?' : x === '**' ? '.*' : x === '*' ? '[^/]*' : x === '?' ? '[^/]' : x.replace(/[.+^${}()|[\]\\]/g, '\\$&'))).join('')
    cache.set(pattern, found = new RegExp(`${whole ? '^' : '(?:^|/)'}${body}(?:/|$)`, 'i'))
  }
  return found
}

/** Several can be typed at once, with commas between them. */
export const patternsIn = (text: string) => text.split(',').map((x) => x.trim()).filter((x) => /[^/\s]/.test(x))
/** The first one that fits to a path, or to a folder around it */
export const fitting = (patterns: string[], path: string): string | undefined => patterns.find((p) => regex(p).test(path))
/** For exactly this file or folder. A comma would end the pattern. */
export const patternFor = (path: string) => (path.includes('/') ? path : `/${path}`).replaceAll(',', '?')

export interface Rules { include: string[]; exclude: string[] }
/** Nothing in `include`: everything */
export const isImported = (rules: Rules, file: string) => (!rules.include.length || !!fitting(rules.include, file)) && !fitting(rules.exclude, file)

const typeOf = (file: string) => /[^/](\.[^./]+)$/.exec(file)?.[1]?.toLowerCase()
/** The types of these files as patterns, the most frequent one first */
export function typesOf(files: Iterable<string>): { pattern: string; files: number }[] {
  const count = new Map<string, number>()
  for (const f of files) { const type = typeOf(f); if (type) count.set(type, (count.get(type) ?? 0) + 1) }
  return [...count].map(([type, n]) => ({ pattern: `*${type}`, files: n })).sort((a, b) => b.files - a.files || a.pattern.localeCompare(b.pattern))
}
