import type { ChecksumFormula, Group } from '../../api/types'
import { createSearch } from '../../shared/search'

/** Formulas of known algorithms. The Data IDs are only examples, because no DBC has them. */
export const KNOWN: { title: string; hint: string; formula: (counter: string) => string }[] = [
  { title: 'E2E profile 1', hint: 'AUTOSAR E2E profile 1. Enter the Data ID of the message instead of 0x34, 0x12: its low byte first.', formula: () => 'crc8(0x1D, 0, 0, 0x34, 0x12, data)' },
  { title: 'E2E profile 2', hint: 'AUTOSAR E2E profile 2. Enter the 16 numbers of the Data ID list: the counter picks one of them.', formula: (counter) => `crc8(0x2F, 0xFF, 0xFF, data, pick(${counter}, ${Array.from({ length: 16 }, (_, i) => i + 1).join(', ')}))` },
  { title: 'E2E profile 5', hint: 'AUTOSAR E2E profile 5, with 16 bits. Enter the Data ID instead of 0x34, 0x12: its low byte first.', formula: () => 'crc16(0x1021, 0xFFFF, 0, data, 0x34, 0x12)' },
  { title: 'CRC-8 J1850', hint: 'CRC-8 of SAE J1850, without an ID.', formula: () => 'crc8(0x1D, 0xFF, 0xFF, data)' },
  { title: 'CRC-8', hint: 'CRC-8 with the polynomial 0x07. Change the polynomial, the start value and the final XOR.', formula: () => 'crc8(0x07, 0, 0, data)' },
  { title: 'CRC-16', hint: 'CRC-16 with the polynomial 0x1021 (CCITT).', formula: () => 'crc16(0x1021, 0xFFFF, 0, data)' },
  { title: 'Sum', hint: 'All other bytes added.', formula: () => 'sum(data)' },
  { title: 'Inverted sum', hint: '0xFF minus the sum of all other bytes.', formula: () => '0xFF - sum(data)' },
  { title: 'XOR', hint: 'The XOR of all other bytes.', formula: () => 'xor(data)' },
  { title: 'J1939 TSC1', hint: 'The 3-bit checksum of the message TSC1 in J1939, over the data, the counter and the ID.', formula: () => { const s = 'sum(data, id & 0xFF, id >> 8 & 0xFF, id >> 16 & 0xFF, id >> 24)'; return `((${s} >> 6 & 3) + (${s} >> 3) + ${s}) & 7` } },
]

/** What a formula can have, see backend/app/processing/frame_formula.py. */
export const PARTS: [part: string, meaning: string][] = [
  ['data', 'All bytes of the frame, without the checksum'],
  ['byte(3)', 'One byte. The first one is byte 0'],
  ['bytes(1, 7)', 'Byte 1 to 7. The checksum in it counts as 0'],
  ['id', 'The CAN ID. id & 0xFF is its lowest byte'],
  ['length', 'How many bytes the frame has'],
  ['crc8(0x1D, 0xFF, 0xFF, data)', 'Polynomial, start value, final XOR, then the bytes in their order. Also crc16, crc32 and crc64.\nWith an r at the end, such as crc8r, the bits are reflected'],
  ['sum(data)', 'Adds bytes and numbers'],
  ['xor(data)', 'XOR of bytes and numbers'],
  ['nibbles(data)', 'Both halves of every byte, for example sum(nibbles(data))'],
  ['pick(Counter, 0x12, 0x34)', 'The first number when Counter is 0, the second when it is 1 …'],
  ['where(byte(1) == 0, 0xFF, 0)', 'The first number if the condition is true, otherwise the second'],
]

/** Without a wildcard, it is exactly this name. */
export function isNamed(typed: string, name: string): boolean {
  if (!/[*?]/.test(typed)) return typed.trim().toLowerCase() === name.toLowerCase()
  return createSearch(typed, { mode: 'wildcards', matchCase: false, comments: false }).test({ name })
}

/** The formula of the user for this signal: the first one that fits, as in the backend. */
export const formulaFor = (formulas: ChecksumFormula[], message: string, signal: string) =>
  formulas.find((f) => isNamed(f.signal, signal) && (!f.message.trim() || isNamed(f.message, message))) ?? null

/** The signals of the DBC files that a message and a signal name choose. */
export const chosenBy = ({ message, signal }: Pick<ChecksumFormula, 'message' | 'signal'>, groups: Group[]): string[] => [
  ...new Set(groups.filter((g) => g.kind === 'decoded' && (!message.trim() || isNamed(message, g.name))).flatMap((g) => g.signals.filter((s) => isNamed(signal, s.name)).map((s) => `${g.name}.${s.name}`))),
]

/** With this formula instead of the old one for the signal. A new one is first, so that it counts. */
export function withFormula(formulas: ChecksumFormula[], old: ChecksumFormula | null, now: ChecksumFormula | null): ChecksumFormula[] {
  const same = (a: ChecksumFormula, b: ChecksumFormula) => a.message.toLowerCase() === b.message.toLowerCase() && a.signal.toLowerCase() === b.signal.toLowerCase()
  const rest = formulas.filter((f) => f !== old && !(now && same(f, now)))
  return now ? [now, ...rest] : rest
}
