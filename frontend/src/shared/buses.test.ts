import { expect, it } from 'vitest'
import { busOf, channelCell, channelName, channelShort, FLEXRAY, idText, withoutCycle } from './buses'

const id = (channel: number, can_id: number, extended = false) => idText({ channel, can_id, extended })

it('names the channels of all buses', () => {
  expect([1, 1002, 2001, 3001, 4001].map(channelName)).toEqual(['CAN 1', 'LIN 2', 'FlexRay 1', 'Ethernet 1', 'Ethernet PDU 1'])
  expect([1, 1002, 2001, 3001, 4001].map(channelShort)).toEqual(['1', 'L2', 'F1', 'E1', 'P1'])
  expect([2, 1002].map(channelCell)).toEqual([2, 'LIN 2'])
  expect(busOf(2001)).toBe(FLEXRAY)
})

it('writes identifiers as the engineers of each bus do', () => {
  expect([id(1, 0x100), id(1, 0x18f00400, true), id(1001, 0x2d)]).toEqual(['0x100', '0x18F00400', '0x2D'])
  const frame = (23 << 9) | (3 << 7) | 5
  expect([id(2001, frame), id(2001, withoutCycle(2001, frame)), id(2001, (60 << 9) | (1 << 7))]).toEqual(['23 A+B [5]', '23 A+B', '60 A [0]'])
  expect([id(3001, (17 << 16) | 30490), id(3001, 1 << 16), id(3001, 0x0806), id(3001, 0x1234)]).toEqual(['UDP 30490', 'ICMP', 'ARP', '0x1234'])
  expect(id(4001, 0xf2348001)).toBe('0xF2348001') // does not fit into a signed number
  expect(withoutCycle(4001, 0xf2348001)).toBe(0xf2348001)
})
