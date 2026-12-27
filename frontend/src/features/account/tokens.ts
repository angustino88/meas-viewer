import type { AiState } from '../../api/types'

/** The last letters of a saved token. A short one does not even show these. */
export const ending = (own: { ending: string } | null) => own?.ending ? `…${own.ending}` : 'your token'

/** With whose token the AI is asked, in the account */
export function whichToken({ own }: AiState) {
  if (!own?.used) return 'Token of the server'
  if (own.outdated) return 'Enter your own token again'
  return own.ending ? `Your own token ${ending(own)}` : 'Your own token'
}

export const tokenBody = (token: string, model: string) => ({ token: token.trim(), model: model.trim() })
