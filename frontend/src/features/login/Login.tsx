import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import { ApiError, api } from '../../api/client'
import type { AuthConfig } from '../../api/types'
import { leaveSettings, loadSettings, sendSettings } from '../../shared/settings'
import { Notice, Spinner } from '../../shared/ui'
import { forgetFeedback } from '../feedback/state'
import { MembershipButton } from '../membership/Membership'
import { ROLES } from '../membership/membership'
import { forgetUploads } from '../files/uploads'
import { flushSession } from '../workspace/session'
import { DriveScene } from './DriveScene'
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
      <DriveScene />
      <div className="welcome">
        <h1>Meadas</h1>
        <p className="tagline">Measurement Data Analysis System</p>
        <p>Open MF4, MDF, BLF, ASC and ByteSoup recordings in the browser.</p>
        {failure && <Notice tone="error">{failure}</Notice>}
        <button type="button" className="primary" onClick={() => startLogin(config).catch((e: Error) => setFailure(e.message))}>
          Sign in with Microsoft
        </button>
      </div>
    </main>
  )
}

export function UserMenu() {
  const client = useQueryClient()
  const user = useMe().data?.user
  if (!user) return null
  async function signOut() {
    forgetUploads()
    forgetFeedback()
    await Promise.all([flushSession(), leaveSettings()])
    await api.logout()
    location.hash = '#/'
    // Nothing of this user may stay visible for the next one.
    client.removeQueries({ predicate: (q) => !['auth-config', 'finish-login', 'me'].includes(q.queryKey[0] as string) })
    client.resetQueries({ queryKey: ['me'] })
  }
  return (
    <div className="user">
      <MembershipButton />
      <span title={`${user.username}\n${ROLES[user.role]}`}>{user.name}</span>
      <button type="button" onClick={signOut}>Sign out</button>
    </div>
  )
}
