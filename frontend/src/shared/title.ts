import { useEffect } from 'react'

const NAME = 'Meadas'
/** As in index.html, so that the title does not change while the page loads. */
const START = 'Measurement Data Analysis System'
/** `Meadas: what is open`. The most exact part comes first, because a tab of the browser only shows the start. What is empty is left out, and without anything it is the start page. */
export const titleOf = (...parts: (string | false | null | undefined)[]) => `${NAME}: ${parts.filter(Boolean).join(' · ') || START}`

/** The title of the browser tab, for the history and the name of a PDF too. Every page sets its own, so none has to take it back. */
export function useTitle(...parts: Parameters<typeof titleOf>) {
  const title = titleOf(...parts)
  useEffect(() => { document.title = title }, [title])
}
