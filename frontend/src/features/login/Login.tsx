import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import { ApiError, api } from '../../api/client'
import type { AuthConfig } from '../../api/types'
import { loadSettings, sendSettings } from '../../shared/settings'
import { useTitle } from '../../shared/title'
import { Notice, Spinner } from '../../shared/ui'
import { shortLine } from '../account/authors'
import { MOST_SIGNALS, useWorkspace } from '../workspace/store'
import { DriveScene } from './DriveScene'
import { finishLogin, startLogin } from './entra'

/** The graph has to know its limit before it draws anything. */
const readMe = async () => {
  const me = await api.me()
  useWorkspace.setState({ most: me.user.signals ?? MOST_SIGNALS })
  return me
}
const ME = { queryKey: ['me'], queryFn: readMe, staleTime: Infinity, retry: false }
export const useMe = () => useQuery(ME)

const CONFIG = { queryKey: ['auth-config'], queryFn: api.authConfig, staleTime: Infinity }
/** Who made the tool, from the settings of the server. Empty when it does not say so. */
export const useAuthors = () => useQuery(CONFIG).data?.authors ?? []

/** Shows the app to signed-in users only. */
export function LoginGate({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const config = useQuery(CONFIG)
  const login = useQuery({
    queryKey: ['finish-login'],
    queryFn: () => finishLogin(config.data!),
    enabled: config.isSuccess,
    staleTime: Infinity, gcTime: Infinity, retry: false,
  })
  const me = useQuery({ ...ME, enabled: login.isFetched })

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
  useTitle('Sign in')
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
      {config.authors.length > 0 && <p className="login-author">Developed by <b>{shortLine(config.authors)}</b></p>}
    </main>
  )
}
