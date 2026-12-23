import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { CheckNames, Group } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { useBus } from './bus'
import { namedSignals, readNames } from './checkNames'

/** A DBC does not mark counters and checksums, so the user can say how they are called. */
export function CheckNamesDialog({ open, onClose, groups }: { open: boolean; onClose: () => void; groups: Group[] }) {
  return (
    <Dialog title="Counter and CRC names" open={open} onClose={onClose} className="names-dialog">
      <Loaded groups={groups} done={onClose} />
    </Dialog>
  )
}

function Loaded({ groups, done }: { groups: Group[]; done: () => void }) {
  const names = useQuery({ queryKey: ['check-names'], queryFn: api.checkNames, staleTime: 0, gcTime: 0 })
  if (names.error) return <Notice tone="error">{names.error.message}</Notice>
  return names.data ? <Form old={names.data} groups={groups} done={done} /> : <Spinner label="Loading" />
}

function Form({ old, groups, done }: { old: CheckNames; groups: Group[]; done: () => void }) {
  const client = useQueryClient()
  const [counters, setCounters] = useState(old.counters.join('\n'))
  const [checksums, setChecksums] = useState(old.checksums.join('\n'))
  const [formulas, setFormulas] = useState(old.formulas)
  const typed = { counters: readNames(counters), checksums: readNames(checksums), formulas }
  const found = namedSignals(typed, groups)
  const save = useMutation({
    mutationFn: () => api.saveCheckNames(typed),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['bus'] }) // of every recording
      void client.invalidateQueries({ queryKey: ['frames'] }) // the trace can leave counters and CRCs out
      useBus.setState({ view: 'checks', search: '', channel: null }) // the findings would not show a counter that is right
      done()
    },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate() }
  return (
    <form onSubmit={submit}>
      <p>Usual names, such as AliveCounter, BZ, CRC or Checksum, are found without this. Enter other names of your DBC files here, one per line.</p>
      <Field label="Live counters" example={'HeartBeat\n*_SeqNo'} text={counters} set={(x) => { setCounters(x); save.reset() }} typed={typed.counters} found={found.counters} />
      <Field label="Checksums (CRC)" example="E2E_Check" text={checksums} set={(x) => { setChecksums(x); save.reset() }} typed={typed.checksums} found={found.checksums} />
      {formulas.length > 0 && (
        <div>
          <p>Own formulas for checksums</p>
          <ul className="names-formulas">{formulas.map((f) => (
            <li key={`${f.message}.${f.signal}`}><span title={f.formula}><b>{f.message || 'All messages'}.{f.signal}</b> <code>{f.formula}</code></span><IconButton icon="close" label={`Remove the formula of ${f.message || 'all messages'}.${f.signal}`} onClick={() => setFormulas(formulas.filter((x) => x !== f))} /></li>
          ))}</ul>
        </div>
      )}
      <p className="muted small">A part of the name is enough. With *, HB* starts and *HB ends the name. The names hold for all your recordings. After saving you see the result of every signal.</p>
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        <button type="submit" className="primary" disabled={save.isPending}>Save and check</button>
      </footer>
    </form>
  )
}

function Field({ label, example, text, set, typed, found }: { label: string; example: string; text: string; set: (text: string) => void; typed: string[]; found: string[] }) {
  return (
    <div>
      <label>{label}<textarea rows={3} spellCheck={false} placeholder={example} value={text} onChange={(e) => set(e.target.value)} /></label>
      {typed.length > 0 && (
        <p className="small names-found" title={found.join('\n')}>
          {found.length ? <><b>{formatCount(found.length)} signal{found.length > 1 ? 's' : ''} in this recording:</b> {found.slice(0, 8).join(', ')}{found.length > 8 && ' …'}</> : 'No signal in this recording has such a name.'}
        </p>
      )}
    </div>
  )
}
