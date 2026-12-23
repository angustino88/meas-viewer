import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import { ApiError, api } from '../../api/client'
import type { AuthConfig } from '../../api/types'
import { leaveSettings, loadSettings, sendSettings } from '../../shared/settings'
import { Notice, Spinner } from '../../shared/ui'
import { forgetUploads } from '../files/uploads'
import { flushSession } from '../workspace/session'
import { finishLogin, startLogin } from './entra'

export const useMe = () => useQuery({ queryKey: ['me'], queryFn: api.me, staleTime: Infinity, retry: false })

/** Shows the app to signed-in users only. */
export function LoginGate({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const config = useQuery({ queryKey: ['auth-config'], queryFn: api.authConfig, staleTime: Infinity })
  const login = useQuery({
    queryKey: ['finish-login'],
    queryFn: () => finishLogin(config.data!),
    enabled: config.isSuccess,
    staleTime: Infinity, gcTime: Infinity, retry: false,
  })
  const me = useQuery({
    queryKey: ['me'], queryFn: api.me, staleTime: Infinity, retry: false,
    enabled: login.isFetched,
  })

  // Another PC can change them, so they are read again when the user comes back to this page.
  const user = me.data?.user.id
  const settings = useQuery({
    queryKey: ['settings', user], queryFn: () => loadSettings(user!).then(() => true), enabled: !!user,
    staleTime: 30_000, refetchOnWindowFocus: true, retry: false, gcTime: Infinity,
  })
  useEffect(() => {
    const closed = () => void sendSettings(true)
    addEventListener('pagehide', closed)
    return () => removeEventListener('pagehide', closed)
  }, [])

  // Any request can find out that the session has ended.
  useEffect(() => {
    const ended = () => client.invalidateQueries({ queryKey: ['me'] })
    addEventListener('session-ended', ended)
    return () => removeEventListener('session-ended', ended)
  }, [client])

  if (config.error) return <div className="center"><Notice tone="error">{config.error.message}</Notice></div>
  const signedOut = me.error instanceof ApiError && me.error.status === 401
  if (config.data && signedOut) return <LoginPage config={config.data} error={login.error?.message} />
  if (me.error) return <div className="center"><Notice tone="error">{me.error.message}</Notice></div>
  if (!me.data || settings.isPending) return <div className="center"><Spinner label="Loading" /></div>
  return children
}

function LoginPage({ config, error }: { config: AuthConfig; error?: string }) {
  const [failure, setFailure] = useState(error)
  return (
    <main className="login">
      <Caliper />
      <h1>Measurement Viewer</h1>
      <p className="muted">Look at MF4, MDF, BLF and ASC recordings in the browser.</p>
      {failure && <Notice tone="error">{failure}</Notice>}
      <button type="button" className="primary" onClick={() => startLogin(config).catch((e: Error) => setFailure(e.message))}>
        Sign in with Microsoft
      </button>
    </main>
  )
}

/** A speed curve measured between two probes: what this tool does. */
function Caliper() {
  return (
    <svg className="caliper" viewBox="0 0 720 190" aria-hidden="true">
      <path className="curve one" d="M0 160H70L190 70H232L250 62H372L486 160H560L660 78H720" />
      <path className="curve two" d="M0 150H64L96 92L98 122L136 76L138 108L176 66L178 98L236 74H372L392 58L394 92L424 74L426 112L456 98L458 132L486 150H556L588 92L590 122L628 78L630 108L668 70H720" />
      <rect className="span" x="190" y="26" width="296" height="164" />
      <path className="probe-line" d="M190 14V190" />
      <path className="probe-line p2" d="M486 14V190" />
      <path className="dim" d="M190 26H298M378 26H486M198 22L190 26L198 30M478 22L486 26L478 30" />
      <text x="338" y="31" textAnchor="middle">12.480 s</text>
    </svg>
  )
}

export function UserMenu() {
  const client = useQueryClient()
  const user = useMe().data?.user
  if (!user) return null
  async function signOut() {
    forgetUploads()
    await Promise.all([flushSession(), leaveSettings()])
    await api.logout()
    location.hash = '#/'
    // Nothing of this user may stay visible for the next one.
    client.removeQueries({ predicate: (q) => !['auth-config', 'finish-login', 'me'].includes(q.queryKey[0] as string) })
    client.resetQueries({ queryKey: ['me'] })
  }
  return (
    <div className="user">
      <span title={user.username}>{user.name}</span>
      <button type="button" onClick={signOut}>Sign out</button>
    </div>
  )
}
