/**
 * Short names for the tabs. Recordings of one test have long names that differ only at the end, such as
 * `2026-12-22_Project_BrakeTest_Run_01.blf`, and a tab would cut off just that. So what nearly all of them share is left out.
 */
const LONG = 24 // letters that fit into a tab anyway
const WORTH = 4 // less is not worth a “…”
const MOST = 0.75 // of the files must share it: a single other file changes nothing

const stem = (filename: string) => filename.replace(/\.[^.]+$/, '') // the format is next to the name
/** Words with what separates them from the next one: `BrakeRun_01` is `Brake`, `Run_`, `01`. */
const wordsOf = (name: string) => name.match(/(\p{Lu}+(?!\p{Ll})|\p{Lu}?[\p{Ll}\p{Lo}]+|\p{N}+|[^\p{L}\p{N}]+|.)[^\p{L}\p{N}]*/gu) ?? []
const length = (words: string[]) => words.join('').length

/** One for each file, in the same order. A name that is shortened has a “…” where something is missing. */
export function tabNames(filenames: string[]): string[] {
  const all = new Map(filenames.map((f) => [stem(f), wordsOf(stem(f))]))
  if (all.size < 2 || Math.max(...[...all.keys()].map((s) => s.length)) <= LONG) return filenames

  // The longest start that most of them have. At least one word of each name must be left.
  const count = new Map<string, number>()
  for (const words of all.values()) for (let k = 1; k < words.length; k++) {
    const start = words.slice(0, k).join('')
    count.set(start, (count.get(start) ?? 0) + 1)
  }
  const least = Math.max(all.size * MOST, 2)
  const start = [...count].filter(([s, n]) => n >= least && s.length >= WORTH).reduce((best, [s]) => (s.length > best.length ? s : best), '')
  // Not only `startsWith`, which is also true in the middle of a word.
  const cut = (words: string[]) => { let k = 0; for (let n = 0; n < start.length; k++) n += words[k]?.length ?? Infinity; return k }
  const group = [...all].filter(([, words]) => { const k = cut(words); return k < words.length && words.slice(0, k).join('') === start })
  let first = group.length ? cut(group[0]![1]) : 0
  const rests = group.map(([, words]) => words.slice(first))

  // The same at the end, but only for all of these, so that no two of them get the same name.
  let last = 0
  const shortest = Math.min(...rests.map((r) => r.length))
  while (last < shortest - 1 && rests.every((r) => r.at(-1 - last) === rests[0]!.at(-1 - last))) last++
  if (last && length(rests[0]!.slice(-last)) < WORTH) last = 0

  // A number alone says little: `Run_01`.
  const before = first ? group[0]![1][first - 1]! : ''
  if (/^\p{L}{2}/u.test(before) && rests.some((r) => /^\p{N}/u.test(r[0]!))) first--
  const short = new Map(group.map(([name, words]) => {
    const middle = words.slice(first, words.length - last).join('')
    return [name, `${first ? '…' : ''}${last ? `${middle.replace(/[^\p{L}\p{N}]+$/u, '') || middle}…` : middle}`]
  }))
  if ((!first && !last) || new Set(short.values()).size < short.size) return filenames
  return filenames.map((f) => short.get(stem(f)) ?? f)
}
