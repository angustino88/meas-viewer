/** Bytes that a CAN FD frame can have, by the code in its DLC field. */
const FD_LENGTHS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64]

/** The code in the frame. The recording holds the number of bytes instead. */
export function dlcCode(length: number, fd: boolean): number {
  const code = fd ? FD_LENGTHS.indexOf(length) : length
  return code < 0 ? length : code
}

/** Number of bytes in "FD 77 00". */
export const byteCount = (data: string) => (data ? (data.length + 1) / 3 : 0)

/** Characters that this many bytes need, with a wider gap after every eighth. */
export const dataWidth = (bytes: number) => (bytes ? bytes * 3 - 1 + Math.floor((bytes - 1) / 8) : 0)

export interface Run { text: string; changed: boolean; found?: boolean }

/** The data as text with a gap after every 8 bytes, split where changed and unchanged bytes meet, or found and other ones. */
export function dataRuns(data: string, previous: string | null = null, marks: boolean[] = []): Run[] {
  if (!data) return []
  const old = previous?.split(' ')
  const runs: Run[] = []
  data.split(' ').forEach((byte, i) => {
    const changed = !!old && byte !== old[i]
    const gap = i === 0 ? '' : i % 8 ? ' ' : '  '
    const last = runs.at(-1)
    const found = !!marks[i]
    if (last && last.changed === changed && !!last.found === found) last.text += gap + byte
    else if (found) {
      if (last && !last.found) last.text += gap // the mark starts at the byte
      runs.push({ text: last?.found ? gap + byte : byte, changed, found })
    } else runs.push({ text: gap + byte, changed })
  })
  return runs
}
