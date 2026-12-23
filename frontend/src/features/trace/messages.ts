import type { MessageChoice } from '../../api/types'

export const isShown = (choice: MessageChoice, key: string) => !choice || choice.keys.includes(key) !== choice.hide

/**
 * After "Untick all", the ticked messages are the only ones. Otherwise the unticked ones are hidden, and all
 * else stays, such as error frames without an ID.
 */
export function choose(choice: MessageChoice, keys: string[], shown: boolean): MessageChoice {
  const { hide, keys: old } = choice ?? { hide: true, keys: [] }
  const next = new Set(old)
  for (const key of keys) {
    if (shown === hide) next.delete(key)
    else next.add(key)
  }
  return hide && !next.size ? null : { hide, keys: [...next] }
}

export function choiceText(choice: MessageChoice): string {
  if (!choice) return 'Messages'
  const n = choice.keys.length
  return `${n} message${n === 1 ? '' : 's'}${choice.hide ? ' hidden' : ''}`
}
