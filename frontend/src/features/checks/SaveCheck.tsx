import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { Group } from '../../api/types'
import { useEvents } from '../analysis/events'
import { useLayout } from '../workspace/shortcuts'
import { toCheck } from './checks'

/** Saves the search in the form for every new recording of the workspace. */
export function SaveCheck({ workspace, groups, done }: { workspace: string; groups: Group[]; done: () => void }) {
  const client = useQueryClient()
  const [name, setName] = useState('')
  const [must, setMust] = useState(false)
  const checks = useQuery({ queryKey: ['checks', workspace], queryFn: () => api.checks(workspace) })
  const typed = name.trim().replace(/\s+/g, ' ')
  const save = useMutation({
    mutationFn: async () => {
      const check = toCheck(useEvents.getState().draft, groups)
      if (typeof check === 'string') throw new Error(check)
      return api.saveCheck(workspace, { ...check, name: typed, must_happen: must })
    },
    onSuccess: (now) => {
      client.setQueryData(['checks', workspace], now)
      void client.invalidateQueries({ queryKey: ['measurements'] })
      useLayout.setState({ toast: `“${typed}” is checked in every new recording from now on` })
      done()
    },
  })
  const exists = checks.data?.searches.some((x) => x.name === typed)
  const submit = (e: FormEvent) => { e.preventDefault(); if (typed) save.mutate() }
  return (
    <form className="save-check" onSubmit={submit}>
      <input autoFocus aria-label="Name of the check" placeholder="Name, such as Overspeed" maxLength={120} value={name} onChange={(e) => { setName(e.target.value); save.reset() }} />
      <select aria-label="When the check fails" value={must ? 'must' : 'never'} onChange={(e) => setMust(e.target.value === 'must')}>
        <option value="never">Fails when it happens</option>
        <option value="must">Fails when it never happens</option>
      </select>
      <button type="submit" className="primary" disabled={!typed || save.isPending}>{exists ? 'Replace check' : 'Save check'}</button>
      <button type="button" onClick={done}>Cancel</button>
      {save.error && <p className="error-text" role="alert">{save.error.message}</p>}
    </form>
  )
}
