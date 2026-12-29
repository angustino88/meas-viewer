import { expect, it } from 'vitest'
import { addressesIn, forgetAddress, namesIn, plain, remember, type Used } from './history'

it('writes an address always in the same way, and without a token', () => {
  for (const x of ['https://github.com/owner/name', 'git clone https://GitHub.com/owner/name.git', 'git@github.com:owner/name.git', ' www.github.com/owner/name/ ', 'https://ann:secret@github.com/owner/name', 'ann:secret@github.com/owner/name', 'ssh://git@github.com/owner/name.git', 'https://github.com/owner/name?token=secret#readme']) expect(plain(x), x).toBe('github.com/owner/name')
  expect(plain('https://github.com/owner/name/tree/main/src/a.git')).toBe('github.com/owner/name/tree/main/src/a.git')
  expect(plain('https://bitbucket.org/a/b/src/4be1/x/?at=feature%2Fx&t=secret')).toBe('bitbucket.org/a/b/src/4be1/x?at=feature%2Fx')
})

const all = [['a/b', '', 'main'], ['a/b/tree/main/src', 'v2', 'v2'], ['a/b', 'v1', 'v1'], ['c/d', '', 'main'], ['a/b', '', 'main']]
  .reduce<Used[]>((list, [path, ref, name]) => remember(list, { address: `https://github.com/${path}`, ref: ref!, name: name! }), [])

it('has each address and each version once, the latest first', () => {
  expect(all).toHaveLength(4)
  expect(addressesIn(all).map((x) => [x.address, x.name])).toEqual([['https://github.com/a/b', 'main'], ['https://github.com/c/d', 'main'], ['https://github.com/a/b/tree/main/src', 'v2']])
  expect(namesIn(all, 'git@github.com:A/b.git')).toEqual(['main', 'v1', 'v2'])
  expect(namesIn(all, 'https://github.com/a')).toEqual([])
  expect(namesIn(all, '')).toEqual([])
})

it('knows the repositories of Bitbucket Data Center', () => {
  const server = 'https://git.example.com'
  expect(plain(`git clone ${server}/scm/ecu/brake.git`)).toBe('git.example.com/scm/ecu/brake')
  const used = remember(remember([], { address: `${server}/scm/ecu/brake.git`, ref: '', name: 'main' }), { address: `${server}/scm/ecu/gateway.git`, ref: '', name: 'v2' })
  expect(namesIn(used, `${server}/projects/ECU/repos/brake/browse/src?at=refs%2Fheads%2Fmain`)).toEqual(['main'])
  expect(namesIn(remember([], { address: `${server}/x/scm/~ann/brake.git`, ref: '', name: 'v1' }), `${server}/x/users/ann/repos/brake`)).toEqual(['v1'])
})

it('forgets an address', () => {
  expect(addressesIn(forgetAddress(all, 'https://github.com/a/b')).map((x) => x.address)).toEqual(['https://github.com/c/d', 'https://github.com/a/b/tree/main/src'])
  let many: Used[] = []
  for (let i = 0; i < 150; i++) many = remember(many, { address: `github.com/a/r${i}`, ref: '', name: 'main' })
  expect([many.length, many[0]!.address]).toEqual([100, 'https://github.com/a/r149'])
})
