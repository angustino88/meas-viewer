import { expect, it } from 'vitest'
import { readAnswer, sha256 } from './entra'

it('creates the PKCE challenge of RFC 7636', async () => {
  expect(await sha256('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk')).toBe('E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM')
})

it('only reacts to a real answer from Microsoft', () => {
  expect(readAnswer('#code=a&state=b')?.get('code')).toBe('a')
  expect(readAnswer('#error=access_denied&state=b')).not.toBeNull()
  for (const hash of ['', '#/', '#/m/0123456789abcdef0123456789abcdef', '#code=a']) expect(readAnswer(hash)).toBeNull()
})
