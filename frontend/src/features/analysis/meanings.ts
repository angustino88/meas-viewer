import type { MeaningOfNumber, Meanings } from '../../api/types'

const capital = (text: string) => text && text[0]!.toUpperCase() + text.slice(1)
export const nameOf = (means: string) => (means === 'invalid' ? 'Invalid (not used)' : capital(means))

/** What happens with a number for which the user has chosen nothing. */
export function withoutChoice({ text, means, alone }: MeaningOfNumber, { understood, state }: Pick<Meanings, 'understood' | 'state'>): string {
  if (means) return `${nameOf(means)} (text)`
  if (alone) return alone === 'not reverse' ? 'Not reverse' : `${capital(alone)} (number)`
  if (!state) return 'A measured value'
  return understood ? 'Not known' : text ? 'As it is written' : 'Only its number'
}
/** Numbers in the recording that the viewer cannot read. */
export const unknownOf = ({ numbers, understood, state }: Meanings) => (understood && state ? numbers.filter((x) => x.here && !x.own && !x.means && !x.alone) : [])
