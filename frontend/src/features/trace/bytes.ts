/** Bytes that a CAN FD frame can have, by the code in its DLC field. */
const FD_LENGTHS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64]

/** The code in the frame. The recording holds the number of bytes instead. */
export function dlcCode(length: number, fd: boolean): number {
  const code = fd ? FD_LENGTHS.indexOf(length) : length
  return code < 0 ? length : code
}

/** Bytes on the bus: a CAN FD frame cannot have every length, so it is filled up. */
export const sentLength = (length: number) => FD_LENGTHS.find((n) => n >= length) ?? length

/** Number of bytes in "FD 77 00". */
export const byteCount = (data: string) => (data ? (data.length + 1) / 3 : 0)

/** Bytes in a row of the trace: those of the longest CAN frame. A frame of Ethernet can have 1500, which are in its details. */
export const ROW_BYTES = 64
export const rowData = (data: string) => (byteCount(data) > ROW_BYTES ? data.slice(0, 3 * ROW_BYTES - 1) : data)

/** Characters that this many bytes need, with a wider gap after every eighth. */
export const dataWidth = (bytes: number) => (bytes ? bytes * 3 - 1 + Math.floor((bytes - 1) / 8) : 0)

/** The bytes as ASCII, with a dot for every one that is no character. */
export const plainText = (data: string) => (data ? data.split(' ').map((byte) => {
  const code = parseInt(byte, 16)
  return code >= 0x20 && code < 0x7f ? String.fromCharCode(code) : '.'
}).join('') : '')

export interface Run { text: string; changed: boolean; found?: true; placed?: true }

/**
 * The data as text with a gap after every 8 bytes, split where changed and unchanged bytes meet, or marked and other
 * ones. `found` marks whole bytes, `placed` the two digits of each byte on their own.
 */
export function dataRuns(data: string, previous: string | null = null, found: boolean[] = [], placed: Record<number, [boolean, boolean]> = {}): Run[] {
  if (!data) return []
  const old = previous?.split(' ')
  const runs: Run[] = []
  const add = (text: string, changed: boolean, found?: boolean, placed?: boolean) => {
    const last = runs.at(-1)
    if (last && last.changed === changed && !!last.found === !!found && !!last.placed === !!placed) last.text += text
    else runs.push({ text, changed, ...(found && { found }), ...(placed && { placed }) })
  }
  data.split(' ').forEach((byte, i) => {
    const changed = !!old && byte !== old[i]
    const [high, low] = placed[i] ?? [false, false]
    if (i) {
      // A mark starts and ends at a byte, and not in the gap beside it.
      const before = runs.at(-1)!
      const starts = (found[i] && !before.found) || (high && !before.placed)
      add(i % 8 ? ' ' : '  ', starts ? before.changed : changed, found[i] && before.found, high && before.placed)
    }
    add(byte[0]!, changed, found[i], high)
    add(byte[1]!, changed, found[i], low)
  })
  return runs
}
