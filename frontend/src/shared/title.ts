import { useEffect } from 'react'

const NAME = 'Meadas'
/** What is most exact comes first, because a tab of the browser only shows the start. What is empty is left out. */
export const titleOf = (...parts: (string | false | null | undefined)[]) => [...parts.filter(Boolean), NAME].join(' · ')

/** The title of the browser tab, for the history and the name of a PDF too. Every page sets its own, so none has to take it back. */
export function useTitle(...parts: Parameters<typeof titleOf>) {
  const title = titleOf(...parts)
  useEffect(() => { document.title = title }, [title])
}
