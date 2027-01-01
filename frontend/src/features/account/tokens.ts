import type { AiDay, AiNumbers, AiState, TokenServer } from '../../api/types'
import { formatCount, formatShort } from '../../shared/format'
import { tokensOf, totalOf } from '../admin/report'

type Own = NonNullable<AiState['own']>

/** The last letters of the token. A short one does not even show these. */
export const ending = (own: Pick<Own, 'ending'> | null) => own?.ending ? `…${own.ending}` : 'your token'

/** With whose token the AI is asked, in the account */
export function whichToken(state: Pick<AiState, 'own' | 'uses' | 'providers'>) {
  const { own, uses, providers } = state
  if (uses === 'server') return 'Token of the server'
  if (!own) return 'Enter your own token'
  if (own.outdated) return 'Enter your own token again'
  if (providers.find((x) => x.name === own.provider)?.sign_in) return own.provider
  const at = providers.length > 1 ? `, ${own.provider}` : ''
  return `Your own token${own.ending ? ` ${ending(own)}` : ''}${at}`
}

/** Nothing can be asked before this person has entered a token, or has chosen that of the server. */
export const needsToken = (state: Pick<AiState, 'available' | 'own' | 'uses'> | undefined) => !!state?.available && state.uses === 'own' && (!state.own || state.own.outdated)

/** What somebody reads who has neither */
export function howToBegin({ providers, server }: Pick<AiState, 'providers' | 'server'>) {
  const possible = providers.filter((x) => x.takes_own)
  const github = possible.some((x) => x.sign_in)
  const also = server ? ' You can also choose the token of the server.' : ''
  if (github && possible.every((x) => x.sign_in)) return { title: 'Sign in with GitHub first', about: `Your questions use your plan of GitHub Copilot.${also}`, button: 'Sign in with GitHub' }
  return { title: `Enter your own token for the AI${github ? ', or sign in with GitHub,' : ''} first`, about: `Your questions use it, and nobody else can.${also}`, button: github ? 'Choose my AI' : 'Enter my token' }
}

export const tokenBody = (provider: string, token: string, model: string) => ({ provider, token: token.trim(), model: model.trim() })

/** The sum of today and the days before it. The last row is always today, and days without a question have none. */
export function inLastDays(history: AiDay[], days: number): AiNumbers {
  const first = Date.parse(history.at(-1)!.day) - (days - 1) * 86_400_000
  return totalOf(history.filter((x) => Date.parse(x.day) >= first))
}

/** Where an AI does not say the tokens, at least how often it was asked */
export function usedText(x: AiNumbers) {
  const tokens = tokensOf(x)
  return tokens || !x.questions ? `${formatShort(tokens)} tokens` : `${formatCount(x.questions)} ${x.questions === 1 ? 'request' : 'requests'}`
}

/** What there is for a server, in the list of the tokens */
export function aboutToken({ own, allowed }: Pick<TokenServer, 'own' | 'allowed'>) {
  if (own && !allowed) return 'Not used any more'
  if (!allowed) return 'Not possible without HTTPS'
  if (!own) return 'No token'
  if (!own.works) return 'Enter it again'
  return `${own.ending ? `…${own.ending}` : 'Entered'}, ${own.kept ? 'in all your browsers' : 'until you sign out'}`
}

/** Jira Data Center has no tokens that can only read. */
export const alwaysWrites = (x: Pick<TokenServer, 'service' | 'cloud'>) => x.service === 'jira' && !x.cloud

/** In the account */
export function howManyTokens(servers: Pick<TokenServer, 'own'>[]) {
  const mine = servers.filter((x) => x.own)
  if (mine.some((x) => !x.own!.works)) return 'Look at one again'
  return mine.length ? `${mine.length} entered` : 'None yet'
}

/** The saved token that an import of this repository uses, if there is one */
export function savedFor(servers: TokenServer[], address: string) {
  const host = /^\s*(?:git clone\s+)?(?:\w+:\/\/)?(?:[^@/\s]+@)?(?:www\.)?([^/:\s]+)(:\d+)?/i.exec(address)
  if (!host?.[1]) return undefined
  const [name, port] = [host[1].toLowerCase(), host[2] ?? '']
  return servers.find((x) => x.service === 'git' && x.own?.works && (x.address === name + port || (/ssh:|@/.test(address) && x.address.split(':')[0] === name)))
}
