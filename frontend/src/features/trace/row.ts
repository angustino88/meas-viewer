import type { ContainedPdu, Frame, Group } from '../../api/types'
import { busOf, channelName, CAN, ETHERNET, FLEXRAY, LIN } from '../../shared/buses'

const hex2 = (n: number) => n.toString(16).toUpperCase().padStart(2, '0')
export const j1939Text = (j: NonNullable<Frame['j1939']>) =>
  `PGN ${j.pgn} · from ${hex2(j.source)}${j.destination === null ? '' : ` to ${hex2(j.destination)}`}`

/** What the ARXML file does not know has only its ID. */
export const pduName = (pdu: ContainedPdu) => pdu.name ?? `0x${pdu.header?.toString(16).toUpperCase()}`
const contents = (pdus: ContainedPdu[]) => (pdus.length ? [...new Set(pdus.map(pduName))].join(', ') : 'empty')

/** What is next to the name of the message. */
export const besideName = (row: Frame) =>
  [row.j1939 && j1939Text(row.j1939), row.multiplexer, row.pdus && contents(row.pdus), row.pdu && `in ${row.pdu.container}`].filter(Boolean).join(' · ')

/** In the column of the message. A frame of Ethernet has no name, but says from where to where it goes. */
export const nameText = (row: Frame) => (row.name ? [row.name, besideName(row)].filter(Boolean).join(' ') : row.route ?? '')

export function frameType(row: Frame): string {
  if (row.error) return row.error_type ?? 'Error'
  const bus = busOf(row.channel)
  if (bus !== CAN) return bus === LIN ? 'LIN' : bus === FLEXRAY ? (row.remote ? 'Null frame' : 'FlexRay') : bus === ETHERNET ? 'Ethernet' : 'PDU'
  if (row.remote) return 'Remote'
  if (!row.fd) return 'CAN'
  return ['FD', row.brs && 'BRS', row.esi && 'ESI'].filter(Boolean).join(' ')
}

/** The signals of this message in the list on the left. */
export function groupOf(row: Frame, groups: Group[]): Group | undefined {
  if (row.pdu) return pduGroup(row.name, row, groups)
  const name = row.j1939 ? `${row.name} (SA 0x${hex2(row.j1939.source)})` : row.name
  return groups.find((g) => g.name === name && g.source === channelName(row.channel))
}

/** Those of a PDU in a container, see `attach` in services/databases.py. */
export const pduGroup = (name: string | null, row: Pick<Frame, 'channel'>, groups: Group[]): Group | undefined =>
  groups.find((g) => g.name === name && g.source === `${channelName(row.channel)} container`)

/** All groups with signals of this row. */
export function groupsOf(row: Frame, groups: Group[]): Group[] {
  const names = [...new Set(row.pdus?.map((p) => p.name))]
  return [groupOf(row, groups), ...names.map((name) => pduGroup(name, row, groups))].filter((g) => g !== undefined)
}
