export type About = 'common' | 'where' | 'how' | 'helps' | 'differs'
export type Point = { about: About; text: string; cases: string[] }
/** `again`: one of its cases has changed since. `more`: cases of the problem that are not in it */
export type Experience = { id: string; title: string; checked: boolean; again: boolean; at: string; points: Point[]; more: number }

export const ABOUT: Record<About, string> = {
  common: 'What the cases have in common',
  where: 'Where it holds',
  how: 'How to look for it',
  helps: 'What has helped, and what has not',
  differs: 'What is different',
}

/** The titles of the cases that say it, so that a person can look there */
export function saidBy(point: Point, titles: ReadonlyMap<string, string>) {
  return point.cases.map((id) => titles.get(id)).filter((x) => x !== undefined).map((x) => `“${x}”`).join(', ')
}

/** What is saved when an expert has read it: without the points that are empty now */
export const kept = (points: Point[]) => points.map((x) => ({ ...x, text: x.text.trim() })).filter((x) => x.text)
