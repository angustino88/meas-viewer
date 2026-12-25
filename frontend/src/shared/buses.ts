import { formatCanId } from './format'

/** The buses of a recording, as in domain/buses.py: channel 1 is CAN 1, and 1001 is LIN 1. DoIP is only there in the diagnostics. */
export const CAN = 0, LIN = 1, FLEXRAY = 2, ETHERNET = 3, PDU = 4, DOIP = 5
const NAMES = ['CAN', 'LIN', 'FlexRay', 'Ethernet', 'Ethernet PDU', 'DoIP']
const SHORT = ['', 'L', 'F', 'E', 'P', 'IP'] // for narrow columns
const STEP = 1000

export const busName = (bus: number) => NAMES[bus] ?? 'Bus'
export const busOf = (channel: number) => Math.floor(channel / STEP)
export const channelName = (channel: number) => `${NAMES[busOf(channel)] ?? 'Channel'} ${channel % STEP}`
export const channelShort = (channel: number) => `${SHORT[busOf(channel)] ?? ''}${channel % STEP}`
/** In a table for another program. Those of CAN stay numbers there. */
export const channelCell = (channel: number) => (busOf(channel) === CAN ? channel : channelName(channel))

const CYCLE = 0x3f, ANY_CYCLE = 0x40 // of FlexRay, in the lowest bits

/** Other cycles of a FlexRay slot are the same message in a list. */
export const withoutCycle = (channel: number, id: number) => (busOf(channel) === FLEXRAY ? ((id & ~CYCLE) | ANY_CYCLE) >>> 0 : id)

/** The frames that carry DoIP on the same channel: TCP with its port. */
export const doipFrames = (channel: number) => ({ channel: ETHERNET * STEP + (channel % STEP), can_id: 6 * 0x10000 + 13400, extended: false })

const LOGICAL = 2 ** 32 // in a number of an ECU: this is a logical address, and no CAN identifier

/** By which files with names know an ECU, as in domain/buses.py. */
export const ecuNumber = (channel: number, id: number) => (busOf(channel) === DOIP ? LOGICAL + (id & 0xffff || id >>> 16) : id)
export const isLogical = (number: number) => number >= LOGICAL
export const ecuNumberText = (number: number) => (isLogical(number) ? hex(number - LOGICAL, 4) : hex(number, 1))

const SIDES = ['', ' A', ' B', ' A+B']
const PROTOCOLS: Record<number, string> = { 1: 'ICMP', 2: 'IGMP', 6: 'TCP', 17: 'UDP', 58: 'ICMPv6' }
const ETHER_TYPES: Record<number, string> = {
  0x0800: 'IPv4', 0x0806: 'ARP', 0x86dd: 'IPv6', 0x22f0: 'AVTP', 0x88b5: 'Experimental', 0x88cc: 'LLDP', 0x88e5: 'MACsec', 0x88f7: 'PTP', 0x892d: 'FlexRay tunnel',
}
const hex = (n: number, digits: number) => `0x${n.toString(16).toUpperCase().padStart(digits, '0')}`

/** An identifier as the user reads it. Of FlexRay: slot, channels and, of a single frame, the cycle. */
export function idText({ channel, can_id: id, extended }: { channel: number; can_id: number; extended: boolean }): string {
  switch (busOf(channel)) {
    case LIN: return hex(id, 2)
    case FLEXRAY: return `${id >>> 9}${SIDES[(id >>> 7) & 3]}${id & ANY_CYCLE ? '' : ` [${id & CYCLE}]`}`
    case ETHERNET: {
      const protocol = id >>> 16, port = id & 0xffff
      if (!protocol) return ETHER_TYPES[port] ?? hex(port, 4)
      return `${PROTOCOLS[protocol] ?? `IP ${protocol}`}${port ? ` ${port}` : ''}`
    }
    case PDU: return hex(id, 8)
    case DOIP: return id & 0xffff ? `${hex(id >>> 16, 4)} to ${hex(id & 0xffff, 4)}` : hex(id >>> 16, 4) // a request, or an ECU
    default: return formatCanId(id, extended)
  }
}
