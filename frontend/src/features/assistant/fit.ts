import type { FitReason } from '../../api/types'

export const SAYS: Record<FitReason['says'], string> = { same: 'the same', partly: 'partly the same', other: 'different', unknown: 'not known' }

/** In one line: what is the same and what is different. The rest is said too, so that nobody takes it for fitting */
export function fitText(reasons: FitReason[]) {
  const of = (...says: FitReason['says'][]) => reasons.filter((x) => says.includes(x.says)).map((x) => x.about.toLowerCase()).join(', ')
  const parts = ([[of('same'), 'The same'], [of('partly'), 'Partly the same'], [of('other'), 'Different'], [of('unknown'), 'Not known']] as const).filter(([names]) => names)
  return parts.map(([names, word]) => `${word}: ${names}.`).join(' ')
}
