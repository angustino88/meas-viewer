/** As many as `--person-…` in styles.css. */
const COLORS = 6

const placeOf = (name: string) => [...name].reduce((sum, x) => (sum * 31 + x.codePointAt(0)!) % 9973, 0) % COLORS

/**
 * The color of each person in a live session. It comes from the name, so it is the same in every window and in the next
 * session too. When it is taken already, the next free one is used, in the order in which people have joined.
 */
export function personColors(names: string[]): Map<string, string> {
  const found = new Map<string, string>()
  const taken = new Set<number>()
  for (const name of names) {
    if (found.has(name)) continue
    let at = placeOf(name)
    while (taken.size < COLORS && taken.has(at)) at = (at + 1) % COLORS
    taken.add(at)
    found.set(name, `var(--person-${at + 1})`)
  }
  return found
}

/** “Ann Example (AB/CDE)” is AE. */
export function initials(name: string): string {
  const words = name.replace(/\(.*/, '').split(/\s+/).filter((x) => /^\p{L}/u.test(x))
  const [first, last] = [words[0], words.length > 1 ? words.at(-1) : undefined]
  return `${[...(first ?? name.trim())][0] ?? '?'}${last ? [...last][0] : ''}`.toUpperCase()
}
