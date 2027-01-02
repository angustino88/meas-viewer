import { useQuery } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import { Icon } from '../../shared/ui'

/** A field for the name of a person, with the people who fit to it. `pick` returns whether it has worked. */
export function FindPerson({ action, busy, without = [], onType, pick, children }: { action: string; busy: boolean; without?: string[]; onType: () => void; pick: (username: string) => Promise<unknown>; children?: ReactNode }) {
  const [text, setText] = useState('')
  const words = text.trim(), enough = words.length > 1
  const found = useQuery({ queryKey: ['people', words], queryFn: () => api.people(text), enabled: enough, placeholderData: (before) => before })
  const offered = enough ? found.data?.filter((x) => !without.includes(x.username)) ?? [] : []
  const add = (username: string) => { void pick(username).then(() => setText(''), () => {}) } // the page shows what was wrong
  const submit = (e: FormEvent) => { e.preventDefault(); if (words) add(words) }
  return (
    <>
      <form onSubmit={submit}>
        <input aria-label="Name of the person" placeholder="Name or user name" autoComplete="off" value={text} onChange={(e) => { setText(e.target.value); onType() }} />
        {children}
        <button type="submit" className="primary" disabled={!words || busy}>{action}</button>
      </form>
      {offered.length > 0 && (
        <ul className="people" aria-label="Matching people">
          {offered.map((x) => <li key={x.username}><button type="button" disabled={busy} title={`${action}: ${x.name}`} onClick={() => add(x.username)}><Icon name="plus" size={14} /><b>{x.name}</b><span className="muted small name">{x.username}</span></button></li>)}
        </ul>
      )}
    </>
  )
}
