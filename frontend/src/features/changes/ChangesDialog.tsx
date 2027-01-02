import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { queryClient } from '../../api/queryClient'
import type { Change, Group, Identifier, Measurement } from '../../api/types'
import { channelName } from '../../shared/buses'
import { download, downloadFrom } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { refreshFiles } from '../files/Trash'
import { addBeside, drawSame, zoneOf } from '../workspace/compare'
import { openFile } from '../workspace/openFiles'
import { also } from '../spaces/spaces'
import { useLayout } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { ChangeForm } from './ChangeForm'
import { changeable, describe, EMPTY, fit, formOf, isPossible, listFileName, newName, placeText, readList, timeText, writeList } from './changes'
import { betweenProbes } from './open'
import { setList, useChanging } from './state'

const NONE: Change[] = []
const MOST_BYTES = 5e6
interface Props { m: Measurement; groups: Group[] }

/** Makes a new recording from this one, and shows how a changed one was made. */
export function ChangesDialog({ m, groups }: Props) {
  const opens = useChanging((s) => s.opens === m.id) // opening a recording closes all dialogs, so it is not in the layout
  const open = useLayout((s) => s.changing) ?? (opens ? 'edit' : null)
  const [made, setMade] = useState<string | null>(null)
  const { data: now } = useQuery({
    queryKey: ['measurement', 'made', made], queryFn: () => api.measurement(made!), enabled: !!made, staleTime: 0,
    refetchInterval: (q) => (q.state.data && isDone(q.state.data) ? false : 700),
  })
  const done = !!now && isDone(now)
  useEffect(() => {
    if (!done) return
    void refreshFiles()
    if (!useLayout.getState().changing) useLayout.setState(now.status === 'READY' ? { toast: `${now.filename} is ready` } : { notice: `${now.filename}: ${now.error ?? 'It was stopped.'}` })
  }, [done])
  const close = () => { useLayout.setState({ changing: null }); useChanging.setState({ form: null, opens: null }) }
  return (
    <Dialog title={open === 'made' ? 'A changed recording' : 'Change this log'} open={!!open} onClose={close} className="changes-dialog">
      {open === 'made' ? <HowMade m={m} close={close} />
        : made ? <Making m={now} of={m} again={() => setMade(null)} close={close} />
          : <Edit m={m} groups={groups} onMade={(x) => { setMade(x.id); void refreshFiles() }} />}
    </Dialog>
  )
}

const isDone = (m: Measurement) => m.status === 'READY' || m.status === 'FAILED' || m.status === 'CANCELED'

function Edit({ m, groups, onMade }: Props & { onMade: (m: Measurement) => void }) {
  const identifiers = useQuery({ queryKey: ['frames', m.id, 'identifiers'], queryFn: () => api.identifiers(m.id), staleTime: Infinity })
  const list = useChanging((s) => s.lists[m.id]) ?? NONE
  const form = useChanging((s) => s.form)
  const others = useQuery({ queryKey: ['measurements'], queryFn: () => api.measurements(also()) })
  const [typed, setName] = useState<string | null>(null) // null: the proposed one
  const name = typed ?? newName(m.filename, others.data?.map((x) => x.filename))
  const [format, setFormat] = useState<'blf' | 'asc'>(m.format === 'asc' ? 'asc' : 'blf')
  const [repair, setRepair] = useState(true)
  const [wrong, setWrong] = useState<string | null>(null)
  const make = useMutation({
    mutationFn: () => api.makeChanged(m.id, { name: name.trim(), format, repair, changes: list, zone_minutes: zoneOf(m) }),
    onSuccess: onMade,
  })
  const input = useRef<HTMLInputElement>(null)
  const known = changeable(identifiers.data ?? [])
  const change = (next: Change[]) => { setList(m.id, next); make.reset(); setWrong(null) }
  const edit = (next: typeof form) => useChanging.setState({ form: next })

  async function openList(file: File) {
    const found = file.size > MOST_BYTES ? null : readList(await file.text())
    if (!found) return setWrong(`“${file.name}” is not a list of changes. Save one here first, or in a changed recording.`)
    change([...list, ...fit(found, known)])
  }

  if (identifiers.error) return <Notice tone="error">{identifiers.error.message}</Notice>
  if (!identifiers.data) return <Spinner label="Loading" />
  if (!known.length) return <p>This recording has no frames of CAN or CAN FD. Only these can be changed.</p>
  const missing = list.filter((c) => !isPossible(c, known)).length
  return (
    <>
      <p>A new recording with your changes is created. {m.filename} stays as it is.</p>
      {list.length > 0 && (
        <List changes={list} known={known} row={(i) => (
          <>
            <IconButton icon="up" label="Do this change earlier" disabled={!i || !!form} onClick={() => change(list.map((c, n) => (n === i - 1 ? list[i]! : n === i ? list[i - 1]! : c)))} />
            <IconButton icon="edit" label={`Edit ${describe(list[i]!)}`} disabled={!!form} onClick={() => edit({ at: i, form: formOf(list[i]!, known) })} />
            <IconButton icon="trash" label={`Remove ${describe(list[i]!)}`} disabled={!!form} onClick={() => change(list.filter((_, n) => n !== i))} />
          </>
        )} />
      )}
      {form ? (
        <ChangeForm key={form.at ?? 'new'} m={m} groups={groups} known={known} start={form.form} old={form.at !== null} repair={repair}
          onCancel={() => edit(null)}
          onDone={(c) => { change(form.at === null ? [...list, c] : list.map((x, n) => (n === form.at ? c : x))); edit(null) }} />
      ) : (
        <div className="changes-tools">
          <button type="button" className={list.length ? '' : 'primary'} onClick={() => edit({ at: null, form: { ...EMPTY, ...betweenProbes() } })}><Icon name="plus" /> Add a change</button>
          <span className="spacer" />
          <button type="button" title="Adds the changes of a file that was saved here" onClick={() => input.current!.click()}>Open list</button>
          <button type="button" disabled={!list.length} title="Saves the changes as a file, for other recordings" onClick={() => download(new Blob([writeList(list)], { type: 'application/json' }), listFileName(m.filename))}>Save list</button>
          <input ref={input} type="file" accept=".json" hidden onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void openList(file) }} />
        </div>
      )}
      {wrong && <Notice tone="error" onClose={() => setWrong(null)}>{wrong}</Notice>}
      {missing > 0 && <Notice tone="warning">{missing === 1 ? 'One message is' : `${missing} messages are`} not in this recording. Edit or remove {missing === 1 ? 'this change' : 'these changes'} first.</Notice>}
      {list.length > 0 && !form && (
        <form className="changes-save" onSubmit={(e) => { e.preventDefault(); if (name.trim() && !missing) make.mutate() }}>
          <label className="form-row"><span>Name</span><input value={name} maxLength={240} onChange={(e) => setName(e.target.value)} /></label>
          <div className="form-row"><span>File</span>
            <div className="segmented" role="group" aria-label="File">
              <button type="button" aria-pressed={format === 'blf'} onClick={() => setFormat('blf')}>BLF</button>
              <button type="button" aria-pressed={format === 'asc'} onClick={() => setFormat('asc')}>ASC</button>
            </div>
          </div>
          <label className="check" title="Without it, a receiver can reject the frames whose values were changed"><input type="checkbox" checked={repair} onChange={(e) => setRepair(e.target.checked)} /> Correct the checksums of changed frames</label>
          <footer>
            <span className="error-text" role="alert">{make.error?.message}</span>
            <button type="submit" className="primary" disabled={make.isPending || !name.trim() || missing > 0}>Create recording</button>
          </footer>
        </form>
      )}
    </>
  )
}

function List({ changes, known, counts, row }: { changes: Change[]; known?: Identifier[]; counts?: number[] | null; row?: (i: number) => React.ReactNode }) {
  return (
    <ol className="changes-list">
      {changes.map((c, i) => (
        <li key={i}>
          <div>
            <b>{describe(c)}</b>
            <span className={known && !isPossible(c, known) ? 'error-text small' : 'muted small'}>{known && !isPossible(c, known) ? `Not in this recording: ${c.message} ${channelName(c.channel)}` : [isSignal(c) && c.message, placeText(c)].filter(Boolean).join(' · ')}</span>
          </div>
          <span className="small">{timeText(c)}{counts && <span className={counts[i] ? 'muted' : 'error-text'}> · {formatCount(counts[i] ?? 0)} frame{counts[i] === 1 ? '' : 's'}</span>}</span>
          {row && <span className="buttons">{row(i)}</span>}
        </li>
      ))}
    </ol>
  )
}
const isSignal = (c: Change) => !!c.signal

/** The new recording while it is written, and what can be done with it. */
function Making({ m, of, again, close }: { m: Measurement | undefined; of: Measurement; again: () => void; close: () => void }) {
  const compare = useMutation({
    mutationFn: () => addBeside(of.id, [m!.id]),
    onSuccess: () => { drawSame(of.id, m!.id); useLayout.setState({ list: true, listed: m!.id }); close() },
  })
  const save = useMutation({ mutationFn: () => api.original(m!.id), onSuccess: (address) => downloadFrom(address, m!.filename) })
  const beside = useWorkspace((s) => !!m && s.compared.some((c) => c.id === m.id))
  if (!m || !isDone(m)) {
    return (
      <>
        <p role="status">{m?.filename ?? 'The new recording'} is being written. You can close this window and continue working.</p>
        <progress max={1} value={m?.progress ?? 0} aria-label="Progress" />
      </>
    )
  }
  if (m.status !== 'READY') {
    return (
      <>
        <Notice tone="error">{m.error ?? 'It was stopped.'}</Notice>
        <footer><span /><button type="button" onClick={again}>Back to the changes</button></footer>
      </>
    )
  }
  return (
    <>
      <p role="status"><b>{m.filename}</b> is ready. It is also in the list of all files, with the mark “Changed”.</p>
      {m.changed && m.changed.notes.length > 0 && <Notice tone="warning">{m.changed.notes.join(' ')}</Notice>}
      {(compare.error ?? save.error) && <Notice tone="error">{(compare.error ?? save.error)!.message}</Notice>}
      <div className="changes-done">
        <button type="button" className="primary" onClick={() => { close(); openFile(m) }}>Open it</button>
        <button type="button" disabled={compare.isPending || beside} title="Draws the signals of the graph from both recordings" onClick={() => compare.mutate()}><Icon name="compare" /> Compare with this one</button>
        <button type="button" disabled={save.isPending} onClick={() => save.mutate()}><Icon name="download" /> Download</button>
        <span className="spacer" />
        <button type="button" className="link" onClick={again}>Create another one</button>
      </div>
    </>
  )
}

/** Of a recording that was made from another one. */
function HowMade({ m, close }: { m: Measurement; close: () => void }) {
  const how = useQuery({ queryKey: ['changes', m.id], queryFn: () => api.changes(m.id), staleTime: 0 })
  const again = useMutation({
    mutationFn: (source: string) => queryClient.fetchQuery({ queryKey: ['measurement', source], queryFn: () => api.open(source) }),
    onSuccess: (source) => {
      setList(source.id, how.data!.changes)
      close()
      useChanging.setState({ opens: source.id })
      openFile(source)
    },
  })
  if (how.error) return <Notice tone="error">{how.error.message}</Notice>
  if (!how.data) return <Spinner label="Loading" />
  const { source_id, source_name, changes, counts, notes, repair } = how.data
  return (
    <>
      <p>This is not an original recording. It was created from <b>{source_name}</b>{source_id ? '' : ', which was deleted or is not shared with you'}, with {changes.length === 1 ? 'this change' : `these ${changes.length} changes`}:</p>
      <List changes={changes} counts={counts} />
      {!repair && <p className="muted small">The checksums of changed frames were not corrected.</p>}
      {notes.length > 0 && <Notice tone="warning">{notes.join(' ')}</Notice>}
      {again.error && <Notice tone="error">{again.error.message}</Notice>}
      <footer>
        <button type="button" title="Saves the changes as a file, for other recordings" onClick={() => download(new Blob([writeList(changes)], { type: 'application/json' }), listFileName(source_name))}>Save list</button>
        <button type="button" disabled={!source_id || again.isPending} title={source_id ? `Opens ${source_name} with these changes` : 'The original is no longer available'} onClick={() => again.mutate(source_id!)}>Edit and create again</button>
      </footer>
    </>
  )
}
