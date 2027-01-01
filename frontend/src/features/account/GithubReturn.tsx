import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { Notice, Spinner } from '../../shared/ui'
import { readGithub, tellGithub } from './github'

// Runs once when the page loads. Codes work only once, so React must not repeat it.
let running: Promise<void> | null = null

async function finish({ code, state, error }: NonNullable<ReturnType<typeof readGithub>>) {
  history.replaceState(null, '', '/github') // takes the code out of the address bar and the history
  if (error || !code) throw new Error(error === 'access_denied' ? 'You have not allowed Meadas to use your account on GitHub.' : 'GitHub did not complete the sign-in.')
  await api.finishGithub(code, state)
  tellGithub()
}

/** The page to which GitHub leads back. The window with the token for the AI has opened it, and goes on then. */
export function GithubReturn({ answer }: { answer: NonNullable<ReturnType<typeof readGithub>> }) {
  const [result, setResult] = useState<{ error?: string } | null>(null)
  useEffect(() => {
    running ??= finish(answer)
    running.then(() => { setResult({}); window.close() }, (e: Error) => setResult({ error: e.message }))
  }, [answer])
  if (!result) return <div className="center"><Spinner label="Trying GitHub Copilot with your account" /></div>
  return (
    <div className="center">
      <h1>{result.error ? 'The sign-in with GitHub did not work' : 'You are signed in with GitHub'}</h1>
      {result.error && <Notice tone="error">{result.error}</Notice>}
      <p>{result.error ? 'Close this window, and try it again in Meadas.' : 'Close this window, and go on in Meadas.'}</p>
      <button type="button" className="primary" onClick={() => location.assign('/')}>Open Meadas here</button>
    </div>
  )
}
