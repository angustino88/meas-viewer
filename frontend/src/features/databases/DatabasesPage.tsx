import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { Database, PairsByHand } from '../../api/types'
import { Icon, IconButton, Notice, Spinner, ThemeButton } from '../../shared/ui'
import { droppedFiles } from '../files/dropped'
import { UserMenu } from '../login/Login'
import { canEdit, choose, currentOf, EVERYONE, useChosen, useSpaces } from '../spaces/spaces'
import { ACCEPT_DATABASES, type BusChoice, busesOf, DATABASES } from '../trace/databases'
import { addressOf, findBus, readAddress } from './address'
import { Buses } from './Buses'
import { commonBus, partner, sameBus } from './compare'
import { Differences } from './Differences'
import { Library } from './Library'
import { Messages } from './Messages'
import { flipped, NO_PAIRS, savedPairs, savePairs } from './matching'
import { ComparedNodes, NodesOfFile } from './NodeChoice'
import type { NodeFilter } from './nodes'
import { comparisonQuery } from './queries'

type Slot = 'first' | 'second'

/** Files with the same name are told apart by the time when they were added. */
function labels(files: Database[]): Map<string, string> {
  const twice = (f: Database) => files.some((x) => x !== f && x.filename === f.filename)
  return new Map(files.map((f) => [f.id, twice(f) ? `${f.filename}, ${new Date(f.created_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}` : f.filename]))
}

/** Reads the database files of a workspace, and compares two of them. `query` is a part of the address. */
export function DatabasesPage({ query }: { query: string }) {
  const client = useQueryClient()
  const spaces = useSpaces()
  const chosen = useChosen((s) => s.id)
  const current = spaces.data && currentOf(spaces.data, chosen)
  const space = current === EVERYONE ? spaces.data![0]! : current // recordings that are shared one by one have no library
  const editable = !!space && canEdit(space)
  const library = useQuery({ queryKey: ['databases', space?.id], queryFn: () => api.databases(space!.id), enabled: !!space })
  const [over, setOver] = useState(false)
  const [problem, setProblem] = useState('')
  const files = library.data ?? []
  const label = labels(files)
  const choices = busesOf(files.map((f) => ({ ...f, filename: label.get(f.id)! })))
  const refresh = () => client.invalidateQueries({ queryKey: ['databases'] })

  const asked = readAddress(query)
  const found = findBus(files, asked.first)
  const first = choices.find((c) => sameBus(c, found)) ?? null
  const other = first && findBus(files, asked.second, first)
  const second = choices.find((c) => sameBus(c, other)) ?? null
  const missing = library.isSuccess && !library.isFetching && ((asked.first && !first) || (asked.second && !second))
  // The link of somebody else can be for another workspace.
  const elsewhere = asked.space && asked.space !== space?.id && spaces.data?.some((w) => w.id === asked.space) ? asked.space : null
  useEffect(() => { if (elsewhere) choose(elsewhere) }, [elsewhere])

  /** Messages that were joined or separated by hand. Those of the link count, and else those that this browser remembers. */
  const pairsOf = (a: BusChoice | null, b: BusChoice | null): PairsByHand => {
    if (!a || !b) return NO_PAIRS
    if (asked.pairs && sameBus(a, first) && sameBus(b, second)) return asked.pairs
    return asked.pairs && sameBus(a, second) && sameBus(b, first) ? flipped(asked.pairs) : savedPairs(a, b)
  }
  const [, setSaved] = useState(0) // the address can stay the same when all pairs are undone
  const pairs = pairsOf(first, second)
  const setPairs = (to: PairsByHand) => { savePairs(first!, second!, to); setSaved((n) => n + 1); show({ first, second, pairs: to }) }

  const show = (to: { first: BusChoice | null; second?: BusChoice | null; overview?: boolean; node?: NodeFilter | null; pairs?: PairsByHand }) => {
    open.reset(); remove.reset(); setProblem('')
    let node = to.node === undefined ? asked.node : to.node
    if (node && first && second && !to.second && sameBus(to.first, first)) { // the old file alone only knows the old name
      const renamed = client.getQueryData(comparisonQuery(first, second, pairs).queryKey)?.nodes.find((x) => x.name === node!.name)
      if (renamed?.before) node = { ...node, name: renamed.before }
    }
    location.hash = addressOf({ space: space!.id, first: to.first, second: to.second ?? null, overview: !!to.overview, node, pairs: to.pairs ?? pairsOf(to.first, to.second ?? null) })
  }
  /** Another file or bus is on the left. The one on the right follows, when its file has a bus that fits. */
  function pickFirst(to: BusChoice | null) {
    const file = second && files.find((d) => d.id === second.id)
    show({ first: to, second: to && file ? partner(file, to) : null })
  }

  /** The files go to the library of the workspace. The first two of them are shown, from this place on. */
  const open = useMutation({
    mutationFn: async ({ list, slot }: { list: File[]; slot: Slot }) => {
      const wrong = list.find((f) => !DATABASES.includes(f.name.split('.').pop()!.toLowerCase()))
      if (wrong) throw new Error(`${wrong.name}: only DBC, ARXML, KCD and SYM files can be opened here.`)
      const added: Database[] = []
      for (const file of list) added.push(await api.uploadDatabase(space!.id, file))
      const left = slot === 'first' ? partner(added[0]!, null) : first
      const file = added[slot === 'first' ? 1 : 0]
      let right = slot === 'first' && second ? files.find((d) => d.id === second.id) && partner(files.find((d) => d.id === second.id)!, left) : null
      if (file && left) {
        right = partner(file, left)
        if (!right) throw new Error(`${file.filename} has nothing that can be compared with this file.`)
      }
      return { added, left, right: right ?? null }
    },
    onSuccess: ({ added, left, right }) => {
      client.setQueryData<Database[]>(['databases', space!.id], (known = []) => [...known.filter((f) => !added.some((x) => x.id === f.id)), ...added])
      location.hash = addressOf({ space: space!.id, first: left, second: right, overview: false, node: asked.node, pairs: pairsOf(left, right) })
    },
    onSettled: refresh,
  })
  const remove = useMutation({ mutationFn: (id: string) => api.removeDatabase(id), onSettled: refresh })
  const start = (list: File[], slot: Slot) => { if (list.length && editable) { remove.reset(); open.mutate({ list, slot }) } }
  const input = { editable, busy: open.isPending, start }
  const error = library.error ?? spaces.error ?? open.error ?? remove.error

  const nameOf = (x: BusChoice | null) => label.get(x?.id ?? '') ?? ''
  const names: [string, string] = [nameOf(first), nameOf(second)]
  const several = !!first && !!second && first.id !== second.id && files.some((d) => (d.id === first.id || d.id === second.id) && d.clusters.length > 1)
  const overview = several && asked.overview
  const pickBuses = (before: string, after: string) => {
    const find = (id: string, cluster: string) => choices.find((c) => c.id === id && c.cluster === cluster) ?? null
    show({ first: find(first!.id, before), second: find(second!.id, after) })
  }
  const askRemove = (f: Database) => { if (confirm(`Delete “${f.filename}” from the library of “${space!.name}”? Reviews and comments of its comparisons are deleted too.`)) { open.reset(); remove.mutate(f.id) } }

  const slot = (name: Slot, title: string, value: BusChoice | null, usable: BusChoice[], pick: (to: BusChoice | null) => void, none: string) => {
    const at = usable.findIndex((c) => sameBus(c, value))
    return (
      <div className="database-slot">
        <label>{title}
          <select value={at < 0 ? '' : at} onChange={(e) => pick(e.target.value === '' ? null : usable[Number(e.target.value)]!)}>
            <option value="">{none}</option>
            {usable.map((c, i) => <option key={`${c.id}/${c.cluster}`} value={i}>{c.label}</option>)}
          </select>
        </label>
        <OpenButton {...input} slot={name}><Icon name="upload" /> Open file</OpenButton>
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
          {first ? <button type="button" onClick={() => show({ first: null })}><Icon name="back" /> All databases</button>
            : <button type="button" onClick={() => { location.hash = '#/' }}><Icon name="back" /> All files</button>}
          <h2>{second ? 'Compare databases' : 'Databases'}</h2>
          {space && <span className="muted">Library of “{space.name}”</span>}
          {open.isPending && <Spinner label="Reading the file" />}
          <span className="spacer" />
          {first && second && !overview ? <ComparedNodes first={first} second={second} pairs={pairs} value={asked.node} set={(node) => show({ first, second, node })} />
            : first && !second && <NodesOfFile of={first} value={asked.node} set={(node) => show({ first, node })} />}
        </div>
        {first && (
          <div className="database-slots">
            {slot('first', second ? 'Old file' : 'File', first, choices, pickFirst, 'Choose a file')}
            <IconButton icon="swap" label="Swap the two files" disabled={!second} onClick={() => show({ first: second, second: first, overview })} />
            {slot('second', second ? 'New file' : 'Compare with', second, choices.filter((c) => c.bus === first.bus && !sameBus(c, first)), (to) => show({ first, second: to }), 'Nothing')}
            {several && <button type="button" className="toggle" aria-pressed={overview} title="All buses of both files at once" onClick={() => show({ first, second, overview: !overview })}><Icon name="table" /> All buses</button>}
          </div>
        )}
        {error && <Notice tone="error">{error.message}</Notice>}
        {problem && <Notice tone="error">{problem}</Notice>}
        {missing && <Notice tone="warning">{asked.first && !first ? 'The file of this link is' : 'The second file of this link is'} not in this library. It can be deleted, or be in a workspace that you cannot open.</Notice>}
        {first && second && overview ? <Buses first={first.id} second={second.id} names={names} pick={pickBuses} />
          : first && second ? <Differences key={[first, second].map((x) => `${x.id}/${x.cluster}`).join()} first={first} second={second} names={names} space={space!.id} editable={editable} node={asked.node} pairs={pairs} setPairs={setPairs} />
          : first ? <Messages key={`${first.id}/${first.cluster}`} of={first} node={asked.node} />
          : library.isPending ? !error && <Spinner label="Loading" />
          : files.length ? (
            <Library files={files} editable={editable} removing={remove.isPending} remove={askRemove}
              open={(f) => show({ first: partner(f, null) })}
              compare={(a, b) => { const to = commonBus(a, b); if (to) show(to); else setProblem(`${a.filename} and ${b.filename} describe different kinds of buses, so they cannot be compared.`) }}>
              <OpenButton {...input} slot="first"><Icon name="upload" /> Open file</OpenButton>
            </Library>
          ) : editable ? (
            <OpenButton {...input} slot="first" className="first-file">
              <Icon name="upload" size={28} />
              <strong>Drop a file here, or click to choose one</strong>
              <span>DBC, ARXML, KCD or SYM. Two files at once are compared. They go to the library of this workspace, where recordings can use them too.</span>
            </OpenButton>
          ) : <p className="empty">There are no DBC, ARXML, KCD or SYM files here.</p>}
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
