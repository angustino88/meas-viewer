import type { Frame, Group } from '../../api/types'
import { formatCanId, formatSeconds } from '../../shared/format'
import { dlcCode } from './bytes'

const hex2 = (n: number) => n.toString(16).toUpperCase().padStart(2, '0')
export const j1939Text = (j: NonNullable<Frame['j1939']>) =>
  `PGN ${j.pgn} · from ${hex2(j.source)}${j.destination === null ? '' : ` to ${hex2(j.destination)}`}`

/** What is next to the name of the message. */
export const besideName = (row: Frame) => [row.j1939 && j1939Text(row.j1939), row.multiplexer].filter(Boolean).join(' · ')

export function frameType(row: Frame): string {
  if (row.error) return row.error_type ?? 'Error'
  if (row.remote) return 'Remote'
  if (!row.fd) return 'CAN'
  return ['FD', row.brs && 'BRS', row.esi && 'ESI'].filter(Boolean).join(' ')
}

/** The signals of this message in the list on the left. */
export function groupOf(row: Frame, groups: Group[]): Group | undefined {
  const name = row.j1939 ? `${row.name} (SA 0x${hex2(row.j1939.source)})` : row.name
  return groups.find((g) => g.name === name && g.source === `CAN ${row.channel}`)
}

/** A row for a table in another program. */
export const rowText = (row: Frame) => [
  formatSeconds(row.t_ns), row.channel, row.error && !row.can_id ? '' : formatCanId(row.can_id, row.extended), [row.name, row.multiplexer].filter(Boolean).join(' '),
  row.rx ? 'Rx' : 'Tx', frameType(row), dlcCode(row.dlc, row.fd), row.data,
].join('\t')
