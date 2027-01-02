import { expect, it } from 'vitest'
import type { Measurement, Workspace } from '../../api/types'
import { readAddress } from '../databases/address'
import { canEdit, choose, currentOf, EVERYONE, examplesOf, hasWords, inSpace, joinAddress, libraryAddress, openTo, placeAddress, readPlace, titleOfSpace, useChosen } from './spaces'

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

it('leaves the usual name of my own workspace out of the browser tab, and no other', () => {
  const mine = { ...space('a'), name: 'My workspace', mine: true }
  expect(titleOfSpace(mine)).toBeNull()
  expect(titleOfSpace({ ...mine, name: 'Brake tests' })).toBe('Brake tests')
  expect(titleOfSpace({ ...mine, mine: false })).toBe('My workspace') // of somebody else, to an administrator
  expect(titleOfSpace(EVERYONE)).toBe('Shared with everyone')
  expect(titleOfSpace(undefined)).toBeUndefined()
})

it('reads and writes the address of a workspace, a folder and a link for others', () => {
  const id = 'a'.repeat(32), other = 'b'.repeat(32)
  expect(readPlace(placeAddress(id))).toEqual({ space: id, folder: null, join: null })
  expect(readPlace(placeAddress(id, other))).toEqual({ space: id, folder: other, join: null })
  expect(readPlace(joinAddress({ id, link_key: other } as Workspace))).toEqual({ space: id, folder: null, join: other })
  expect(readPlace(placeAddress(EVERYONE))?.space).toBe(EVERYONE)
  for (const hash of ['', '#/', '#/w/', '#/w/x', `#/w/${id}/x/${other}`, `#/m/${id}`]) expect(readPlace(hash)).toBeNull()
})

it('finds a workspace by all words, in any order', () => {
  expect(['', 'winter', 'ROSSI win', 'rossi snow'].map((x) => hasWords('Winter tests Elena Rossi', x))).toEqual([true, true, true, false])
})

it('has an address for the databases of a workspace', () => {
  const id = 'a'.repeat(32)
  expect(readAddress(libraryAddress(id).split('?')[1]!)).toMatchObject({ space: id, first: null, second: null })
})

it('remembers the open folder while the workspace stays the same', () => {
  choose('one', 'folder')
  choose('one') // a recording of it was opened
  expect(useChosen.getState()).toEqual({ id: 'one', folder: 'folder' })
  choose('two')
  expect(useChosen.getState()).toEqual({ id: 'two', folder: null })
})

it('finds the examples, but does not begin with them', () => {
  const examples = { ...space('e', 'view'), examples: true }
  expect(examplesOf(spaces)).toBeUndefined()
  expect(examplesOf([...spaces, examples])).toBe(examples)
  expect(currentOf([...spaces, examples], null)).toBe(spaces[0])
  expect(currentOf([...spaces, examples], 'e')).toBe(examples)
  expect(canEdit(examples)).toBe(false)
})

it('says who can open a workspace', () => {
  const to = (team_id: string | null, team_access: Workspace['team_access'], members = 0) => openTo({ team_id, team_access, members })
  expect([to(null, 'none'), to('a', 'none'), to('a', 'none', 3), to('a', 'edit'), to('a', 'view'), to('a', 'view', 1)])
    .toEqual(['Only one person', 'Selected people', 'Selected people, 3', 'Whole team', 'Whole team, view only', 'Whole team, view only and 1 more'])
})
