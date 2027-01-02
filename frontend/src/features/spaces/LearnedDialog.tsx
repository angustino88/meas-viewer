import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import type { Learned, Workspace } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { filterLearned, learnedCsv, type LearnedRow, meaningOf, readLearned, saidBy } from './learned'
import { canEdit } from './spaces'

const MOST_SHOWN = 200
const AT_ONCE = 1000
const MOST_BYTES = 5e6

/** What people in a workspace have confirmed about signals. Everybody there can see it, and who can edit can change it. */
export function LearnedDialog({ space, open, onClose }: { space: Workspace; open: boolean; onClose: () => void }) {
  return <Dialog title={`Learned signals of “${space.name}”`} open={open} onClose={onClose} className="learned-dialog"><List space={space} /></Dialog>
}

function List({ space }: { space: Workspace }) {
  const client = useQueryClient()
  const [text, setText] = useState('')
  const known = useQuery({ queryKey: ['learned', space.id], queryFn: () => api.learned(space.id), staleTime: 0 })
  const onSettled = () => {
    client.removeQueries({ queryKey: ['vehicle-setup'], type: 'inactive' }) // what is suggested can be different now
    return client.invalidateQueries({ queryKey: ['learned', space.id] })
  }
  const forget = useMutation({ mutationFn: (x: { key: string; mine: boolean }) => api.forgetLearned(space.id, x.key, x.mine), onSettled })
  const load = useMutation({
    mutationFn: async (file: File) => {
      if (file.size > MOST_BYTES) throw new Error('This file is too large.')
      const rows: LearnedRow[] = readLearned(await file.text())
      for (let i = 0; i < rows.length; i += AT_ONCE) await api.importLearned(space.id, rows.slice(i, i + AT_ONCE))
      return rows.length
    },
    onSettled,
  })
  const choose = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', accept: '.csv,.txt,.tsv' })
    input.onchange = () => { if (input.files?.[0]) load.mutate(input.files[0]) }
    input.click()
  }
  const edit = canEdit(space)
  const error = known.error ?? forget.error ?? load.error
  const rows = known.data && filterLearned(known.data, text)
  const remove = (x: Learned) => {
    const others = x.right + x.wrong - (x.mine ? 1 : 0)
    if (!others || confirm(`Delete “${meaningOf(x)}” is “${x.name}” for everyone? ${others === 1 ? 'Another person has' : `${others} other people have`} confirmed or rejected it.`)) forget.mutate({ key: x.key, mine: false })
  }
  return (
    <>
      <p className="muted small">Confirmations with <b>Keep these signals</b> in the vehicle view, and matches confirmed in a search, are stored here. They are suggested to everyone in this workspace, and relevant ones are provided to the AI as examples. {'{n}'} stands for a number.</p>
      <div className="learned-tools">
        <input type="search" aria-label="Search the learned signals" placeholder={known.data ? `Search ${formatCount(known.data.length)}` : 'Search'} value={text} onChange={(e) => setText(e.target.value)} />
        <button type="button" disabled={!known.data?.length} onClick={() => download(new Blob([learnedCsv(known.data!)], { type: 'text/csv' }), 'learned_signals.csv')}>Save as CSV</button>
        {edit && <button type="button" title="Adds the signals of a CSV file as your confirmations" disabled={load.isPending} onClick={choose}>Load CSV</button>}
      </div>
      {error && <Notice tone="error">{error.message}</Notice>}
      {load.isSuccess && <p className="muted small" role="status">{formatCount(load.data)} loaded.</p>}
      {!known.data && !known.error && <Spinner label="Loading" />}
      {known.data?.length === 0 && <p className="empty">No learned signals yet.</p>}
      {!!known.data?.length && !rows?.length && <p className="empty">No results.</p>}
      {!!rows?.length && (
        <div className="learned-list">
          <table>
            <thead><tr><th>Meaning</th><th>Signal</th><th>Confirmed by</th>{edit && <th aria-label="Change" />}</tr></thead>
            <tbody>{rows.slice(0, MOST_SHOWN).map((x) => (
              <tr key={x.key} className={x.right <= x.wrong ? 'off' : ''}>
                <td title={x.meaning}>{meaningOf(x)} {x.kind === 'same' && <span className="muted small">{x.meaning_group}</span>}</td>
                <td><span className="signal">{x.name}</span> <span className="muted small">{[x.group, x.unit].filter(Boolean).join(', ')}</span></td>
                <td className="small" title={x.right === x.wrong ? 'Conflicting confirmations, therefore not suggested' : undefined}>{saidBy(x)}</td>
                {edit && (
                  <td className="buttons">
                    {x.mine && x.right + x.wrong > 1 && <button type="button" className="link small" title="Removes only your confirmation. Those of other people remain" disabled={forget.isPending} onClick={() => forget.mutate({ key: x.key, mine: true })}>Withdraw mine</button>}
                    <IconButton icon="trash" label={`Delete that ${meaningOf(x)} is ${x.name}`} disabled={forget.isPending} onClick={() => remove(x)} />
                  </td>
                )}
              </tr>
            ))}</tbody>
          </table>
          {rows.length > MOST_SHOWN && <p className="muted small">The first {MOST_SHOWN} of {formatCount(rows.length)}. Search for the others.</p>}
        </div>
      )}
    </>
  )
}
