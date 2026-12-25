import { expect, it } from 'vitest'
import { addressOf, readAddress } from './address'
import { parseLook, type ComparisonLook } from './together'

const look: ComparisonLook = {
  shown: { text: 'speed', status: 'changed', levels: ['breaks'], combined: false, open: true, talked: false, chosen: 'M/1', member: null, tab: 'bits' },
  overview: false, node: { name: 'ESP', role: 'sends' }, pairs: { joined: '1-2', apart: '' },
}

it('reads what another window shows', () => {
  expect(parseLook(JSON.parse(JSON.stringify(look)))).toEqual(look)
  expect(parseLook(null)).toBeNull()
  expect(parseLook({ time: {} })).toBeNull() // that of a recording
})

it('takes what it knows from another version', () => {
  const { shown } = parseLook({ ...look, shown: { ...look.shown, tab: 'new', levels: ['breaks', 'new'], status: 'toString', chosen: 7 } })!
  expect(shown).toMatchObject({ tab: 'changes', levels: ['breaks'], status: null, chosen: null })
})

it('keeps the session in the address, also that there are no pairs', () => {
  const session = 'a'.repeat(32), files = { space: 's', first: { id: 'f', cluster: '' }, second: { id: 'g', cluster: 'CAN1' }, overview: false, node: null }
  const address = addressOf({ ...files, pairs: null, session })
  expect(address).toBe(`#/databases?in=s&file=f&with=g&withbus=CAN1&joined=&apart=&session=${session}`)
  expect(readAddress(address.split('?')[1]!)).toEqual({ ...files, pairs: { joined: '', apart: '' }, session })
  expect(readAddress('file=f&session=../x').session).toBeNull()
  expect(addressOf({ ...files, pairs: null })).not.toContain('joined')
})
