import type { AiState, JiraState } from '../../api/types'

type Own = NonNullable<AiState['own']>

/** The last letters of the token. A short one does not even show these. */
export const ending = (own: Pick<Own, 'ending'> | null) => own?.ending ? `…${own.ending}` : 'your token'

/** With whose token the AI is asked, in the account */
export function whichToken({ own }: Pick<AiState, 'own'>) {
  if (!own?.used) return 'Token of the server'
  if (own.outdated) return 'Enter your own token again'
  return own.ending ? `Your own token ${ending(own)}` : 'Your own token'
}

export const tokenBody = (token: string, model: string) => ({ token: token.trim(), model: model.trim() })

/** Whether tickets of Jira can be read, in the account */
export function whichJira({ own, allowed }: Pick<JiraState, 'own' | 'allowed'>) {
  if (!allowed) return 'Not possible without HTTPS'
  if (!own) return 'No token yet'
  if (own.outdated) return 'Enter your token again'
  return own.ending ? `Your token ${ending(own)}` : 'Your token'
}
