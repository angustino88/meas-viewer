import { expect, it } from 'vitest'
import { around, filesBelow, serviceOf, services, shown, toggle } from './folders'

const folders = [['', 1], ['projects', 0], ['projects/assist', 2], ['projects/brake', 0], ['projects/brake/inc', 3], ['projects/brake/src', 4], ['projects/brake/src/deep', 5], ['projects/brake2', 6]].map(([path, files]) => ({ path: path as string, files: files as number }))
const none = new Set<string>()

it('chooses a folder with all that is in it', () => {
  const brake = toggle(folders, none, 'projects/brake')
  expect([...brake]).toEqual(['projects/brake', 'projects/brake/inc', 'projects/brake/src', 'projects/brake/src/deep'])
  expect(filesBelow(folders, brake).get('')).toBe(12)
  expect(filesBelow(folders).get('projects')).toBe(20)
  expect(toggle(folders, brake, 'projects/brake').size).toBe(0)
  expect(toggle(folders, none, '').size).toBe(folders.length)
})

it('leaves out a folder in a chosen one', () => {
  const brake = toggle(folders, none, 'projects/brake')
  const some = toggle(folders, brake, 'projects/brake/src/deep')
  expect([...some]).toEqual(['projects/brake', 'projects/brake/inc', 'projects/brake/src'])
  // Not complete, so a click chooses all of it again.
  expect(toggle(folders, some, 'projects/brake/src').has('projects/brake/src/deep')).toBe(true)
  const inc = toggle(folders, brake, 'projects/brake/src')
  expect([...inc]).toEqual(['projects/brake', 'projects/brake/inc'])
  expect([...toggle(folders, inc, 'projects/brake/inc')], 'a folder without any file is not chosen').toEqual([])
})

it('finds the folder around all chosen ones', () => {
  expect(around(none)).toBe('')
  expect(around(new Set(['projects/brake', 'projects/brake/src']))).toBe('projects/brake')
  expect(around(new Set(['projects/brake/src', 'projects/brake2']))).toBe('projects')
  expect(around(new Set(['projects/brake', '']))).toBe('')
})

it('shows what is open, or what was searched', () => {
  const paths = (open: string[], text = '') => shown(folders, new Set(open), text).map((f) => f.path)
  expect(paths([''])).toEqual(['', 'projects'])
  expect(paths(['', 'projects/brake'])).toEqual(['', 'projects'])
  expect(paths([], 'DEEP')).toEqual(['', 'projects', 'projects/brake', 'projects/brake/src', 'projects/brake/src/deep'])
  expect(paths([''], 'nothing')).toEqual([])
})

it('names the servers', () => {
  expect(services(['github.com', 'bitbucket.org'])).toBe('GitHub or Bitbucket')
  expect(services(['bitbucket.org'])).toBe('Bitbucket')
  expect(services(['github.example.com'])).toBe('GitHub')
  expect(['https://ann@bitbucket.org/a/b', 'git clone https://bitbucket.org/a/b.git', 'bitbucket.org/a/b'].map(serviceOf)).toEqual(['Bitbucket', 'Bitbucket', 'Bitbucket'])
  expect(serviceOf('https://github.com/a/bitbucket.org')).toBe('GitHub')
})
