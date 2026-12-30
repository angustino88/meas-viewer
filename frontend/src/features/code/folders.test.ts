import { expect, it } from 'vitest'
import { countIn, filesIn, type Folder, rowsOf, serviceOf, services, topOf, treeOf } from './folders'

const root = treeOf([
  { path: '', files: ['README.md'] },
  { path: 'libs/common/inc', files: ['Std.h'] },
  { path: 'projects/brake/inc', files: ['Brake10.h', 'Brake2.h'] },
  { path: 'projects/brake/src', files: ['Brake.c'] },
  { path: 'projects/brake/src/test', files: ['Brake_test.c'] },
  { path: 'projects/steering', files: ['Steering.c'] },
])
const at = (path: string, folder: Folder = root): Folder => (folder.path === path ? folder : at(path, folder.folders.find((f) => path === f.path || path.startsWith(`${f.path}/`))!))
const ticked = (...folders: string[]) => new Set(folders.flatMap((f) => filesIn(at(f))))
const shown = (...x: [Iterable<string>, string?, ((f: string) => boolean)?]) => rowsOf(root, 'repo', new Set(x[0]), x[1], x[2]).map((r) => `${' '.repeat(r.depth)}${r.name}`)

it('makes a tree of all folders and files', () => {
  expect(root.folders.map((f) => f.path)).toEqual(['libs', 'projects'])
  expect(at('projects/brake/inc').files, 'numbers in the right order').toEqual(['projects/brake/inc/Brake2.h', 'projects/brake/inc/Brake10.h'])
  expect(filesIn(root)).toHaveLength(7)
  expect(countIn(root).get('projects/brake')).toBe(4)
  expect(countIn(root, (f) => f.endsWith('.c')).get('projects')).toBe(3)
})

it('shows what is open, with folders that have nothing else in one line', () => {
  expect(shown([])).toEqual(['repo'])
  expect(shown([''])).toEqual(['repo', ' libs/common/inc', ' projects', ' README.md'])
  expect(shown(['', 'libs/common/inc'])).toEqual(['repo', ' libs/common/inc', '  Std.h', ' projects', ' README.md'])
  expect(shown(['', 'projects', 'projects/brake'], '', (f) => f.includes('/src/'))).toEqual(['repo', ' projects', '  brake', '   src'])
})

it('has submodules at their place, also without files', () => {
  const module = (path: string, why = '') => ({ path, commit: 'c'.repeat(40), address: `https://github.com/a/${path}`, why, needs_token: !!why })
  const tree = treeOf([{ path: 'libs/com/src/deep', files: ['Com.c'] }, { path: 'main', files: ['Main.c'] }], [module('libs/com'), module('secret/ecu', 'It needs a token.')])
  const names = (open: string[], wanted?: (f: string) => boolean) => rowsOf(tree, 'repo', new Set(open), '', wanted).map((r) => `${' '.repeat(r.depth)}${r.name}${r.folder?.module ? ' @' : ''}`)
  expect(names(['', 'libs/com']), 'the line of a submodule ends with it').toEqual(['repo', ' libs/com @', '  src/deep', ' main', ' secret/ecu @'])
  expect(names([''], () => true), 'nothing to import').toEqual(['repo', ' libs/com @', ' main'])
  expect(countIn(tree).get('secret/ecu')).toBe(0)
})

it('finds files and folders', () => {
  expect(shown([], 'STEER')).toEqual(['repo', ' projects', '  steering', '   Steering.c'])
  expect(shown([], 'common')).toEqual(['repo', ' libs/common/inc'])
  expect(shown([], 'brake/src/t')).toEqual(['repo', ' projects', '  brake', '   src', '    test', '     Brake_test.c'])
  expect(shown([], 'nothing')).toEqual([])
})

it('begins the paths at the folder around all that is ticked', () => {
  expect(topOf(root, ticked(''))).toBe('')
  expect(topOf(root, ticked('projects/brake'))).toBe('projects/brake')
  expect(topOf(root, ticked('projects/brake/src', 'projects/brake/inc'))).toBe('projects/brake')
  expect(topOf(root, ticked('projects/brake/src/test'))).toBe('projects/brake/src/test')
  expect(topOf(root, ticked('projects/brake', 'libs'))).toBe('')
  expect(topOf(root, new Set(['projects/brake/src/Brake.c']))).toBe('projects/brake/src')
  expect(topOf(root, new Set())).toBe('')
})

it('names the servers', () => {
  expect(services(['github.com', 'bitbucket.org'])).toBe('GitHub or Bitbucket')
  expect(services(['bitbucket.org'])).toBe('Bitbucket')
  expect(services(['github.example.com'])).toBe('GitHub')
  expect(['https://ann@bitbucket.org/a/b', 'git clone https://bitbucket.org/a/b.git', 'bitbucket.org/a/b'].map(serviceOf)).toEqual(['Bitbucket', 'Bitbucket', 'Bitbucket'])
  expect(serviceOf('https://github.com/a/bitbucket.org')).toBe('GitHub')
  // On a server of the company
  expect(services(['github.com', 'bitbucket.example.com'])).toBe('GitHub or Bitbucket')
  expect(services(['git.example.com'])).toBe('GitHub or Bitbucket')
  expect(['https://git.example.com/scm/ecu/brake.git', 'https://git.example.com/x/projects/ECU/repos/brake/browse', 'https://bitbucket.example.com:8443/x'].map(serviceOf)).toEqual(['Bitbucket', 'Bitbucket', 'Bitbucket'])
  expect(serviceOf('https://git.example.com/owner/name')).toBe('GitHub')
})
