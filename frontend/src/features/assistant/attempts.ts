export const date = (text: string) => new Date(text).toLocaleDateString('en-GB', { dateStyle: 'medium' })

/** What became of a fix, see backend/app/knowledge/attempts.py */
export interface Attempt {
  id: string
  result: 'worked' | 'failed' | 'back'
  where: string // the vehicle, the version and the conditions
  done: string // empty: what the case says. Else what was done instead
  at: string
  own: boolean // by the team that has written the case
  mine: boolean // by this workspace
  earlier: boolean // about an earlier text of the case
  hidden: boolean // its text stays in its workspace
}

/** On the buttons, and in the list */
export const BECAME: Record<Attempt['result'], string> = { worked: 'It worked', failed: 'It did not work', back: 'The problem came back' }

/** Who has said it, without a name, and when */
export const whoOf = (x: Attempt) => [
  x.mine ? 'this workspace' : x.own ? 'the team of this case' : 'another team', date(x.at),
  x.earlier && 'about an earlier text', x.hidden && 'the details stay in that workspace',
].filter(Boolean).join(' · ')
