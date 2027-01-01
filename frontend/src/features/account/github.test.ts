import { expect, test } from 'vitest'
import { readGithub } from './github'

test('reads what GitHub has added to the address', () => {
  expect(readGithub({ pathname: '/github', search: '?code=abc&state=x%3D' })).toEqual({ code: 'abc', state: 'x=', error: '' })
  expect(readGithub({ pathname: '/github', search: '?error=access_denied&state=x' })).toEqual({ code: '', state: 'x', error: 'access_denied' })
  expect(readGithub({ pathname: '/', search: '?code=abc&state=x' })).toBeNull()
})
