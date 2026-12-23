import { expect, it } from 'vitest'
import type { Measurement, Workspace } from '../../api/types'
import { canEdit, currentOf, EVERYONE, inSpace } from './spaces'

const space = (id: string, role: Workspace['role'] = 'owner') => ({ id, role, name: id }) as Workspace
const recording = (workspace_id: string | null) => ({ workspace_id }) as Measurement
const spaces = [space('first'), space('project'), space('theirs', 'view')]

it('shows the chosen workspace, or the first one when it is gone', () => {
  expect(currentOf(spaces, 'project')).toBe(spaces[1])
  expect(currentOf(spaces, null)).toBe(spaces[0])
  expect(currentOf(spaces, 'of the user before')).toBe(spaces[0])
  expect(currentOf(spaces, EVERYONE)).toBe(EVERYONE)
})

it('keeps the recordings of the workspaces apart', () => {
  const all = [recording('first'), recording('project'), recording(null)]
  expect(all.filter((m) => inSpace(m, spaces[1]!, spaces))).toEqual([all[1]])
  expect(all.filter((m) => inSpace(m, EVERYONE, spaces))).toEqual([all[2]])
  const known = recording('of others') // to an administrator
  expect(inSpace(known, EVERYONE, spaces)).toBe(true)
  expect(inSpace(known, EVERYONE, [...spaces, space('of others')])).toBe(false)
})

it('knows who can change something', () => {
  expect([space('a'), space('a', 'edit'), space('a', 'view')].map(canEdit)).toEqual([true, true, false])
})
