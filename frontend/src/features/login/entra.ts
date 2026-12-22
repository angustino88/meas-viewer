/**
 * Microsoft sign-in in the browser: authorization code flow with PKCE.
 *
 * The browser proves to our server that it started the login itself: Microsoft gets the
 * hash of a secret as the nonce, and only our server gets the secret.
 */
import { api } from '../../api/client'
import type { AuthConfig, User } from '../../api/types'

const STORE = 'login'

interface Pending { state: string; verifier: string; secret: string; returnTo: string }

export const redirectUri = () => location.origin + '/'

const base64url = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)))

export async function sha256(text: string): Promise<string> {
  return base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))))
}

export async function startLogin(config: AuthConfig) {
  if (!globalThis.crypto?.subtle) {
    throw new Error('Signing in needs HTTPS. Open this page with an https:// address.')
  }
  const pending: Pending = { state: random(), verifier: random(), secret: random(), returnTo: location.hash }
  sessionStorage.setItem(STORE, JSON.stringify(pending))
  const query = new URLSearchParams({
    client_id: config.client_id!,
    response_type: 'code',
    response_mode: 'fragment',
    redirect_uri: redirectUri(),
    scope: 'openid profile',
    state: pending.state,
    nonce: await sha256(pending.secret),
    code_challenge: await sha256(pending.verifier),
    code_challenge_method: 'S256',
  })
  location.assign(`${config.authority}/oauth2/v2.0/authorize?${query}`)
}

/** Microsoft's answer after the redirect, or null when this is a normal page load. */
export function readAnswer(hash: string): URLSearchParams | null {
  const answer = new URLSearchParams(hash.replace(/^#/, ''))
  return answer.has('state') && (answer.has('code') || answer.has('error')) ? answer : null
}

// Runs once when the page loads. Codes work only once, so React must not repeat it.
const answer = typeof location === 'undefined' ? null : readAnswer(location.hash)
let running: Promise<User | null> | null = null

export function finishLogin(config: AuthConfig): Promise<User | null> {
  running ??= answer ? exchange(config, answer) : Promise.resolve(null)
  return running
}

async function exchange(config: AuthConfig, answer: URLSearchParams): Promise<User | null> {
  const stored = sessionStorage.getItem(STORE)
  sessionStorage.removeItem(STORE)
  const pending = stored ? (JSON.parse(stored) as Pending) : null
  // Take the code out of the address bar and the history.
  history.replaceState(null, '', location.pathname + (pending?.returnTo ?? ''))
  dispatchEvent(new HashChangeEvent('hashchange'))

  if (!pending || pending.state !== answer.get('state')) {
    throw new Error('This login was not started here, or it is too old. Please sign in again.')
  }
  if (answer.has('error')) {
    throw new Error(answer.get('error') === 'access_denied'
      ? 'The sign-in was canceled.'
      : `Microsoft did not allow the sign-in: ${answer.get('error_description') ?? answer.get('error')}`)
  }
  const response = await fetch(`${config.authority}/oauth2/v2.0/token`, {
    method: 'POST',
    body: new URLSearchParams({
      client_id: config.client_id!,
      grant_type: 'authorization_code',
      code: answer.get('code')!,
      redirect_uri: redirectUri(),
      code_verifier: pending.verifier,
    }),
  }).catch(() => { throw new Error('Microsoft cannot be reached. Check your connection.') })
  const tokens = await response.json().catch(() => null)
  if (!response.ok || !tokens?.id_token) {
    throw new Error(`Microsoft did not complete the sign-in${tokens?.error_description ? `: ${tokens.error_description}` : '.'}`)
  }
  return (await api.login(tokens.id_token, pending.secret)).user
}
