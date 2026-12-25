import { useState } from 'react'

const KEY = 'hidden-notes'
const MOST = 100 // recordings that are remembered, the oldest ones are forgotten

/** Pairs of a recording and the notes that are hidden there. Other notes, after it was processed again, are shown. */
function saved(): [string, string][] {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(found) ? found.filter((x) => Array.isArray(x) && x.length === 2) : []
  } catch { return [] /* damaged, or storage not available */ }
}

export const areHidden = (id: string, notes: string[]) => saved().some(([x, text]) => x === id && text === notes.join('\n'))

export function hideNotes(id: string, notes: string[], hide: boolean) {
  const others = saved().filter(([x]) => x !== id)
  try {
    localStorage.setItem(KEY, JSON.stringify(hide ? [...others, [id, notes.join('\n')]].slice(-MOST) : others))
  } catch { /* storage full or not available: hidden until the page is closed */ }
}

/** If the notes of a recording are hidden in this browser, and a function to change it. */
export function useHiddenNotes(id: string, notes: string[]): [boolean, (hide: boolean) => void] {
  const [chosen, setChosen] = useState<{ id: string; hide: boolean } | null>(null)
  return [chosen?.id === id ? chosen.hide : areHidden(id, notes), (hide) => { hideNotes(id, notes, hide); setChosen({ id, hide }) }]
}
