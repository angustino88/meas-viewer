import type { Algorithm, AlgorithmUse, Group } from '../../api/types'
import { createSearch } from '../../shared/search'

/** What an algorithm can have, see backend/app/processing/frame_formula.py. */
export const PARTS: [title: string, part: string, meaning: string][] = [
  ['data', 'data', 'All protected bytes, without the checksum'],
  ['frame', 'frame[0]', 'One byte of the frame. The first one is byte 0, and the checksum counts as 0'],
  ['bytes', 'bytes(1, 7)', 'Byte 1 to 7. The checksum in it counts as 0'],
  ['id', 'id', 'The ID of the message. id & 0xFF is its lowest byte'],
  ['length', 'length', 'How many bytes the frame has'],
  ['DataID', 'DataID', 'For each custom name, such as DataID, a field is shown below. Its value can be different for every message'],
  ['crc8', 'crc8(0x1D, 0xFF, 0xFF, data)', 'Polynomial, start value, final XOR, then the bytes in their order. Also crc16, crc32 and crc64.\nWith an r at the end, such as crc8r, the bits are reflected'],
  ['sum', 'sum(data)', 'Adds bytes and numbers'],
  ['xor', 'xor(data)', 'XOR of bytes and numbers'],
  ['nibbles', 'nibbles(data)', 'Both halves of every byte, for example sum(nibbles(data))'],
  ['where', 'where(frame[1] == 0, 0xFF, 0)', 'The first number if the condition is true, otherwise the second'],
  ['table', 'T = [0x00, 0x1D, 0x3A]\n', 'A table with numbers. T[x] is one of them, and T[0] is the first'],
  ['for', 'c = 0xFF\nfor b in data:\n    c ^= b\nc', 'Several steps, one after the other. The last line is the result'],
  ['if', 'if c & 0x80:\n    c = (c << 1) ^ 0x1D\nelse:\n    c = c << 1\n', 'A step only for some frames'],
]

/** Without a wildcard, it is exactly this name. */
export function isNamed(typed: string, name: string): boolean {
  if (!/[*?]/.test(typed)) return typed.trim().toLowerCase() === name.toLowerCase()
  return createSearch(typed, { mode: 'wildcards', matchCase: false, comments: false }).test({ name })
}

/** The message of J1939 without its sender, as the backend compares it: EEC1 for "EEC1 (SA 0x00)". */
export const messageName = (shown: string) => shown.replace(/ \(SA 0x[0-9A-F]{2}\)$/, '')

/** What the user has chosen for this signal: the first one that fits, as in the backend. */
export const useFor = (uses: AlgorithmUse[], message: string, signal: string) =>
  uses.find((u) => isNamed(u.signal, signal) && (!u.message.trim() || isNamed(u.message, messageName(message)))) ?? null

/** The signals of the DBC files that a message and a signal name choose. */
export const chosenBy = ({ message, signal }: Pick<AlgorithmUse, 'message' | 'signal'>, groups: Group[]): string[] => [
  ...new Set(groups.filter((g) => g.kind === 'decoded' && (!message.trim() || isNamed(message, messageName(g.name)))).flatMap((g) => g.signals.filter((s) => isNamed(signal, s.name)).map((s) => `${g.name}.${s.name}`))),
]

/** With this use instead of the old one for the signal. A new one is first, so that it counts. */
export function withUse(uses: AlgorithmUse[], old: AlgorithmUse | null, now: AlgorithmUse | null): AlgorithmUse[] {
  const same = (a: AlgorithmUse, b: AlgorithmUse) => a.message.toLowerCase() === b.message.toLowerCase() && a.signal.toLowerCase() === b.signal.toLowerCase()
  const rest = uses.filter((u) => u !== old && !(now && same(u, now)))
  return now ? [now, ...rest] : rest
}

type Library = { algorithms: Algorithm[]; uses: AlgorithmUse[] }

/** With an algorithm that is new (old is null) or changed. A new name is also changed where it is used. */
export function withAlgorithm({ algorithms, uses }: Library, old: string | null, now: Algorithm): Library {
  if (old === null) return { algorithms: [...algorithms, now], uses }
  return {
    algorithms: algorithms.map((a) => (a.name === old ? now : a)),
    uses: uses.map((u) => (u.algorithm === old ? { ...u, algorithm: now.name } : u)),
  }
}

/** Without an algorithm. Its signals are checked by the viewer itself again. */
export const withoutAlgorithm = ({ algorithms, uses }: Library, name: string): Library => ({
  algorithms: algorithms.filter((a) => a.name !== name),
  uses: uses.filter((u) => u.algorithm !== name),
})

export const placeOf = (u: Pick<AlgorithmUse, 'message' | 'signal'>) => `${u.message || 'All messages'}.${u.signal}`
