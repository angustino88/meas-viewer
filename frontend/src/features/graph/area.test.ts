import { expect, it } from 'vitest'
import { areaOf, type LaneBox } from './area'

const lanes: LaneBox[] = [{ id: 'a', top: 0, bottom: 100 }, { id: 'b', top: 100, bottom: 200 }, { id: 'c', top: 200, bottom: 300 }]
const area = (mode: 'x' | 'y' | 'xy', from: [number, number], to: [number, number]) =>
  areaOf(mode, { x: from[0], y: from[1] }, { x: to[0], y: to[1] }, 1000, lanes)

it('is a rectangle inside one lane, in any direction', () => {
  const wanted = { left: 200, right: 400, top: 120, bottom: 180, pane: 'b', x: [0.2, 0.4], y: [0.2, 0.8] }
  expect(area('xy', [200, 120], [400, 180])).toEqual(wanted)
  expect(area('xy', [400, 180], [200, 120])).toEqual(wanted)
})

it('means only the time or only the height when it is flat or narrow', () => {
  expect(area('xy', [200, 120], [400, 130])).toMatchObject({ x: [0.2, 0.4], y: null, top: 100, bottom: 200 })
  expect(area('xy', [200, 120], [210, 170])).toMatchObject({ x: null, y: [0.2, 0.7], left: 0, right: 1000 })
})

it('is a time range for all lanes that it crosses', () => {
  expect(area('xy', [200, 50], [400, 250])).toMatchObject({ x: [0.2, 0.4], y: null, top: 0, bottom: 300 })
  // The pointer has only slipped into the next lane, or the drag is meant for the height.
  expect(area('xy', [200, 150], [400, 210])).toMatchObject({ pane: 'b', y: [0.5, 1], bottom: 200 })
  expect(area('xy', [200, 150], [210, 290])).toMatchObject({ pane: 'b', x: null, y: [0.5, 1] })
})

it('follows the axis mode, and stays inside the graph', () => {
  expect(area('x', [200, 110], [400, 190])).toMatchObject({ x: [0.2, 0.4], y: null })
  expect(area('y', [200, 110], [400, 290])).toMatchObject({ x: null, y: [0.1, 1], pane: 'b' })
  expect(area('xy', [900, 110], [1500, 190])).toMatchObject({ x: [0.9, 1] })
  expect(area('x', [200, 110], [202, 190])).toBeNull()
  expect(area('xy', [200, 400], [400, 450])).toBeNull()
})
