import type { AnalysisResult, TestedOrder, TestedState } from '../../api/types'
import type { IconName } from '../../shared/ui'

export interface Verdict { label: string; about: string; icon: IconName; tone: 'good' | 'some' | 'bad' }

/** How a cause and its effect go together in the recording, always with the word. Its color says how good that is. */
const TESTED: Record<TestedState, Verdict> = {
  fits: { label: 'Fits', about: 'It was there each time when the effect began, and as long as the effect. Another effect of the same cause does this too', icon: 'check', tone: 'good' },
  starts: { label: 'Can have started it', about: 'It was there each time when the effect began, but the effect went on without it', icon: 'check', tone: 'some' },
  partly: { label: 'Fits only partly', about: 'The effect was also there without it. It is not the only cause, or the test has also found another problem', icon: 'question', tone: 'some' },
  always: { label: 'Not conclusive', about: 'It was there nearly the whole time, also without the effect', icon: 'question', tone: 'some' },
  no: { label: 'Does not fit', about: 'It was missing at nearly all of the effects', icon: 'close', tone: 'bad' },
  never: { label: 'Not tested', about: 'The effect was not in the recording in this time', icon: 'question', tone: 'some' },
}

/** What was there each time is only half of it: a cause also begins first. */
export function verdict(state: TestedState, order: TestedOrder = ''): Verdict {
  const of = TESTED[state]
  if (state !== 'fits' && state !== 'starts') return of
  if (order === 'before') return { ...of, label: `${of.label}, begins first`, about: `${of.about}. It began clearly before the effect` }
  if (order === 'together') return { ...of, label: `${of.label}, same time`, tone: 'some', about: `${of.about}. Both began at the same time and the bus transmits sequentially, so their order cannot be determined` }
  if (order === 'after') return { label: 'Begins later', icon: 'question', tone: 'some', about: 'It was there with the effect each time, but began clearly after it. So it is rather another effect' }
  return of
}

/** Numbers and names of the answer that nobody can find in a step */
export function unprovedText({ unproved = [] }: Pick<AnalysisResult, 'unproved'>): string {
  if (!unproved.length) return ''
  return `No step of the assistant has ${unproved.map((x) => `“${x}”`).join(', ')}. Please check ${unproved.length === 1 ? 'it' : 'them'} yourself.`
}
