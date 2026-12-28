/** The people in one line. Not with commas, which can belong to one of them: "Alex Example, Testing" */
export const inLine = (authors: string[]) => authors.join(' · ')

const MOST = 3
/** For the start page, where little space is. "About Meadas" has all of them. */
export const shortLine = (authors: string[]) =>
  authors.length > MOST + 1 ? `${inLine(authors.slice(0, MOST))} and ${authors.length - MOST} more` : inLine(authors)
