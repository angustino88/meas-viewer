/** The way back from the sign-in with GitHub, for GitHub Copilot. It is in a window of its own. */
const CHANNEL = 'github'

/** What GitHub has added to the address, or null on every other page. */
export function readGithub({ pathname, search }: Pick<Location, 'pathname' | 'search'>) {
  if (pathname !== '/github') return null
  const answer = new URLSearchParams(search)
  return { code: answer.get('code') ?? '', state: answer.get('state') ?? '', error: answer.get('error') ?? '' }
}

/** Tells the window in which the sign-in began. */
export function tellGithub() {
  const channel = new BroadcastChannel(CHANNEL)
  channel.postMessage('done')
  channel.close()
}

export function listenForGithub(done: () => void) {
  const channel = new BroadcastChannel(CHANNEL)
  channel.onmessage = done
  return () => channel.close()
}
