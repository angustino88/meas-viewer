import type { AiState } from '../../api/types'
import { formatCount } from '../../shared/format'

type Own = NonNullable<AiState['own']>

/** The last letters of the token. A short one does not even show these. */
export const ending = (own: Pick<Own, 'ending'> | null) => own?.ending ? `…${own.ending}` : 'your token'

/** With whose token the AI is asked, in the account */
export function whichToken({ own }: Pick<AiState, 'own'>) {
  if (!own?.used) return 'Token of the server'
  if (own.outdated) return 'Enter your own token again'
  return own.ending ? `Your own token ${ending(own)}` : 'Your own token'
}

/** How much of the token of the server is used, when each member has a limit */
export const usedToday = ({ day }: Pick<AiState, 'day'>) => day && `${formatCount(day.used)} of ${formatCount(day.limit)} tokens used today`

export const tokenBody = (token: string, model: string) => ({ token: token.trim(), model: model.trim() })
