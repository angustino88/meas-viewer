import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Database } from '../../api/types'
import { Icon, IconButton, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { droppedFiles } from '../files/dropped'
import { UserMenu } from '../login/Login'
import { canEdit, currentOf, EVERYONE, useChosen, useSpaces } from '../spaces/spaces'
import { ACCEPT_DATABASES, type BusChoice, busesOf, DATABASES } from '../trace/databases'
import { Buses } from './Buses'
import { partner, sameBus } from './compare'
import { Differences } from './Differences'
import { Messages } from './Messages'

type Slot = 'first' | 'second'

/** Reads the database files of a workspace, and compares two of them. */
export function DatabasesPage() {
  const client = useQueryClient()
  const spaces = useSpaces()
  const chosen = useChosen((s) => s.id)
  const current = spaces.data && currentOf(spaces.data, chosen)
  const space = current === EVERYONE ? spaces.data![0]! : current // recordings that are shared one by one have no library
  const editable = !!space && canEdit(space)
  const library = useQuery({ queryKey: ['databases', space?.id], queryFn: () => api.databases(space!.id), enabled: !!space })
  const [first, setFirst] = useState<BusChoice | null>(null)
  const [second, setSecond] = useState<BusChoice | null>(null)
  const [over, setOver] = useState(false)
  const [overview, setOverview] = useState(false) // all buses of both files
  const files = library.data ?? []
  const choices = busesOf(files)
  const refresh = () => client.invalidateQueries({ queryKey: ['databases'] })

  /** Another file or bus is on the left. The one on the right follows, when its file has a bus that fits. */
  function pickFirst(to: BusChoice | null, all = files) {
    setFirst(to)
    const file = second && all.find((d) => d.id === second.id)
    setSecond(to && file ? partner(file, to) : null)
  }

  /** The files go to the library of the workspace. The first two of them are shown, from this place on. */
  const open = useMutation({
    mutationFn: async ({ list, slot }: { list: File[]; slot: Slot }) => {
      const wrong = list.find((f) => !DATABASES.includes(f.name.split('.').pop()!.toLowerCase()))
      if (wrong) throw new Error(`${wrong.name}: only DBC, ARXML, KCD and SYM files can be opened here.`)
      const added: Database[] = []
      for (const file of list) added.push(await api.uploadDatabase(space!.id, file))
      return { added, slot }
    },
    onSuccess: ({ added, slot }) => {
      const rest = [...added]
      const left = slot === 'first' ? partner(rest.shift()!, null) : first
      if (slot === 'first') pickFirst(left, [...files, ...added])
      const right = rest.shift()
      if (!right || !left) return
      const to = partner(right, left)
      if (!to) throw new Error(`${right.filename} has nothing that can be compared with this file.`)
      setSecond(to)
    },
    onSettled: refresh,
  })
  const remove = useMutation({
    mutationFn: (id: string) => api.removeDatabase(id),
    onSuccess: (_, id) => {
      if (second?.id === id) setSecond(null)
      if (first?.id === id) pickFirst(null)
    },
    onSettled: refresh,
  })
  const start = (list: File[], slot: Slot) => { if (list.length && editable) { remove.reset(); open.mutate({ list, slot }) } }
  const input = { editable, busy: open.isPending, start }
  const error = library.error ?? spaces.error ?? open.error ?? remove.error

  const nameOf = (x: BusChoice | null) => files.find((d) => d.id === x?.id)?.filename ?? ''
  const names: [string, string] = [nameOf(first), nameOf(second)]
  const several = !!first && !!second && first.id !== second.id && files.some((d) => (d.id === first.id || d.id === second.id) && d.clusters.length > 1)
  const pickBuses = (before: string, after: string) => {
    const find = (id: string, cluster: string) => choices.find((c) => c.id === id && c.cluster === cluster) ?? null
    setSecond(find(second!.id, after))
    setFirst(find(first!.id, before))
    setOverview(false)
  }

  const slot = (name: Slot, label: string, value: BusChoice | null, usable: BusChoice[], pick: (to: BusChoice | null) => void, none: string) => {
    const file = files.find((d) => d.id === value?.id)
    const at = usable.findIndex((c) => sameBus(c, value))
    return (
      <div className="database-slot">
        <label>{label}
          <select value={at < 0 ? '' : at} onChange={(e) => { open.reset(); remove.reset(); pick(e.target.value === '' ? null : usable[Number(e.target.value)]!) }}>
            <option value="">{none}</option>
            {usable.map((c, i) => <option key={`${c.id}/${c.cluster}`} value={i}>{c.label}</option>)}
          </select>
        </label>
        <OpenButton {...input} slot={name}><Icon name="upload" /> Open file</OpenButton>
        {file && editable && <IconButton icon="trash" label={`Delete ${file.filename} from the library`} disabled={remove.isPending}
          onClick={() => { if (confirm(`Delete “${file.filename}” from the library of “${space.name}”?`)) { open.reset(); remove.mutate(file.id) } }} />}
      </div>
    )
  }

  return (
    <div className="files databases-page"
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(editable) } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={async (e) => { e.preventDefault(); setOver(false); start(await droppedFiles(e.dataTransfer), first ? 'second' : 'first') }}>
      <header className="appbar">
        <Icon name="wave" size={20} />
        <h1>Meadas</h1>
        <span className="spacer" />
        <a className="button" href="#/manual/databases" target="_blank" title="The chapter about it, in a new tab"><Icon name="book" /> Manual</a>
        <ThemeButton />
        <UserMenu />
      </header>
      <main>
        <div className="files-head">
          <button type="button" onClick={() => { location.hash = '#/' }}><Icon name="back" /> All files</button>
          <h2>Databases</h2>
          {space && <span className="muted">Library of “{space.name}”</span>}
          {open.isPending && <Spinner label="Reading the file" />}
        </div>
        {library.data && (
          <div className="database-slots">
            {slot('first', 'File', first, choices, (to) => pickFirst(to), 'Choose a file')}
            <IconButton icon="swap" label="Swap the two files" disabled={!first || !second} onClick={() => { setFirst(second); setSecond(first) }} />
            {slot('second', 'Compare with', second, first ? choices.filter((c) => c.bus === first.bus && !sameBus(c, first)) : [], setSecond, first ? 'Nothing' : 'Choose the other file first')}
            {several && <button type="button" className="toggle" aria-pressed={overview} title="All buses of both files at once" onClick={() => setOverview(!overview)}><Icon name="table" /> All buses</button>}
          </div>
        )}
        {error && <Notice tone="error">{error.message}</Notice>}
        {first && second && several && overview ? <Buses first={first.id} second={second.id} names={names} pick={pickBuses} />
          : first && second ? <Differences key={[first, second].map((x) => `${x.id}/${x.cluster}`).join()} first={first} second={second} names={names} space={space!.id} editable={editable} />
          : first ? <Messages key={`${first.id}/${first.cluster}`} of={first} />
          : library.data && (editable ? (
            <OpenButton {...input} slot="first" className="first-file">
              <Icon name="upload" size={28} />
              <strong>{files.length ? 'Choose a file above, or drop one here' : 'Drop a file here, or click to choose one'}</strong>
              <span>DBC, ARXML, KCD or SYM. Two files at once are compared. They go to the library of this workspace, where recordings can use them too.</span>
            </OpenButton>
          ) : <p className="empty">{files.length ? 'Choose a file above.' : 'There are no DBC, ARXML, KCD or SYM files here.'}</p>)}
      </main>
      {over && <div className="drop-hint"><Icon name="upload" size={28} /> {first ? 'Drop to compare' : 'Drop to open'}</div>}
    </div>
  )
}

function OpenButton({ slot, editable, busy, start, className, children }: { slot: Slot; editable: boolean; busy: boolean; start: (list: File[], slot: Slot) => void; className?: string; children: ReactNode }) {
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <button type="button" className={className} disabled={!editable || busy} title={editable ? undefined : 'You can only view this workspace'} onClick={() => input.current?.click()}>{children}</button>
      <input ref={input} type="file" multiple={slot === 'first'} accept={ACCEPT_DATABASES} hidden onChange={(e) => { start([...(e.target.files ?? [])], slot); e.target.value = '' }} />
    </>
  )
}
