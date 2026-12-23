/** Bytes to look for in the data of a frame. */
export interface Pattern {
  text: string // as the server reads it: "8B??30", or "2:8B" for a fixed place. Empty: nothing to look for
  error: string | null
}

const HELP = 'Enter bytes in hex, such as 8B 30. Write ?? for any byte, and 2: 8B for a byte at a fixed place, counted from 0'

/** Understands "8B 30", "8b30", "0x8B, 0x30", "8B ?? 3?" and "2: 8B 30". A single digit is a byte: "8B 1" is 8B 01. */
export function readPattern(typed: string): Pattern {
  if (!typed.trim()) return { text: '', error: null }
  const [, place, rest] = /^\s*(?:(\d{1,2})\s*:)?([^:]*)$/.exec(typed) ?? []
  const words = (rest ?? '').toUpperCase().split(/[\s,;-]+/).filter(Boolean).map((w) => w.replace(/^0X(?=.)/, ''))
  const bytes = words.map((w) => (/^[0-9A-F]$/.test(w) ? `0${w}` : w))
  const text = bytes.join('')
  if (!bytes.length || text.length > 128 || !bytes.every((b) => /^([0-9A-F?]{2})+$/.test(b))) return { text: '', error: HELP }
  return { text: place === undefined ? text : `${Number(place)}:${text}`, error: null }
}

/** For every byte of "FD 77 00", whether it belongs to a place where the pattern fits. */
export function foundBytes(data: string, pattern: string): boolean[] {
  const bytes = data ? data.split(' ') : []
  const found = bytes.map(() => false)
  const [digits, place] = pattern.split(':').reverse()
  const wanted = digits!.match(/../g) ?? []
  if (!wanted.length) return found
  const fits = (at: number) => wanted.every((w, i) => [0, 1].every((k) => w[k] === '?' || w[k] === bytes[at + i]![k]))
  for (let at = 0; at + wanted.length <= bytes.length; at++) {
    if ((place === undefined || at === Number(place)) && fits(at)) found.fill(true, at, at + wanted.length)
  }
  return found
}
