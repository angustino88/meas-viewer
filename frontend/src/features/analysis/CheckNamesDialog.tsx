import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { api } from '../../api/client'
import type { CheckNames, Group } from '../../api/types'
import { formatCount } from '../../shared/format'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { spaceOf } from '../spaces/spaces'
import { useBus } from './bus'
import { placeOf, withoutAlgorithm } from './checksum'
import { namedSignals, readNames } from './checkNames'

/** A DBC does not mark counters and checksums, so the user can say how they are called. */
export function CheckNamesDialog({ open, onClose, measurementId, groups }: { open: boolean; onClose: () => void; measurementId: string; groups: Group[] }) {
  return (
    <Dialog title="Counter and CRC names" open={open} onClose={onClose} className="names-dialog">
      <Loaded workspace={spaceOf(measurementId)} groups={groups} done={onClose} />
    </Dialog>
  )
}

function Loaded({ workspace, groups, done }: { workspace: string | null; groups: Group[]; done: () => void }) {
  const names = useQuery({ queryKey: ['check-names', workspace], queryFn: () => api.checkNames(workspace), staleTime: 0, gcTime: 0 })
  if (names.error) return <Notice tone="error">{names.error.message}</Notice>
  return names.data ? <Form old={names.data} workspace={workspace} groups={groups} done={done} /> : <Spinner label="Loading" />
}

function Form({ old, workspace, groups, done }: { old: CheckNames; workspace: string | null; groups: Group[]; done: () => void }) {
  const client = useQueryClient()
  const [counters, setCounters] = useState(old.counters.join('\n'))
  const [checksums, setChecksums] = useState(old.checksums.join('\n'))
  const [library, setLibrary] = useState({ algorithms: old.algorithms, uses: old.uses })
  const typed = { counters: readNames(counters), checksums: readNames(checksums), ...library }
  const found = namedSignals(typed, groups)
  const save = useMutation({
    mutationFn: () => api.saveCheckNames(workspace, typed),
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
      <p>Usual names, such as AliveCounter, BZ, CRC or Checksum, are found without this. Enter other names of your DBC and ARXML files here, one per line.</p>
      <Field label="Live counters" example={'HeartBeat\n*_SeqNo'} text={counters} set={(x) => { setCounters(x); save.reset() }} typed={typed.counters} found={found.counters} />
      <Field label="Checksums (CRC)" example="E2E_Check" text={checksums} set={(x) => { setChecksums(x); save.reset() }} typed={typed.checksums} found={found.checksums} />
      {library.algorithms.length > 0 && (
        <Entries title="My algorithms for checksums" entries={library.algorithms.map((a) => ({
          key: a.name, text: a.formula, remove: () => setLibrary(withoutAlgorithm(library, a.name)),
          more: library.uses.some((u) => u.algorithm === a.name) ? 'is used below' : 'is not used',
        }))} />
      )}
      {library.uses.length > 0 && (
        <Entries title="Checksums with a chosen algorithm" entries={library.uses.map((u) => ({
          key: placeOf(u), text: Object.entries(u.values).map(([name, value]) => `${name}: ${value}`).join('\n'), remove: () => setLibrary({ ...library, uses: library.uses.filter((x) => x !== u) }),
          more: [u.algorithm, ...Object.entries(u.values).map(([name, value]) => value.includes('\n') ? `${name} from a table` : `${name} ${value}`)].join(', '),
        }))} />
      )}
      <p className="muted small">To add an algorithm, click <b>Algorithm</b> in the row of a checksum in “Counters and CRCs”, or <b>Apply an algorithm</b> above the list for many messages.</p>
      <p className="muted small">A part of the name is enough. With *, HB* starts and *HB ends the name. The names hold for all your recordings. After saving you see the result of every signal.</p>
      <footer>
        <span className="error-text" role="alert">{save.error?.message}</span>
        <button type="submit" className="primary" disabled={save.isPending}>Save and check</button>
      </footer>
    </form>
  )
}

function Entries({ title, entries }: { title: string; entries: { key: string; more: string; text: string; remove: () => void }[] }) {
  return (
    <div>
      <p>{title}</p>
      <ul className="names-formulas">{entries.map((e) => <li key={e.key}><span title={e.text || undefined}><b>{e.key}</b> <span className="muted">{e.more}</span></span><IconButton icon="close" label={`Remove ${e.key}`} onClick={e.remove} /></li>)}</ul>
    </div>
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
