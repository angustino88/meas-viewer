import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Diagnostics, NamesFile, NamesLayer, UsedNames } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { spaceOf } from '../spaces/spaces'
import { forgetResults, reloadGroups } from '../workspace/groups'
import { csvText } from './busTable'
import { type Ecu, ecusOf, layerNotice, layerOf, namesText, useDiagnostics } from './diagnostics'

interface Props { measurementId: string; filename: string; mine: boolean }

const TYPES = '.csv,.pdx,.odx,.odx-d,.cdd'

/** Which files say what the DIDs and DTCs of this recording mean. */
export function NamesDialog({ open, onClose, ...props }: Props & { open: boolean; onClose: () => void }) {
  return (
    <Dialog title="Names and units" open={open} onClose={onClose} className="uds-names-dialog">
      {open && <Files {...props} />}
    </Dialog>
  )
}

function Files({ measurementId, filename, mine }: Props) {
  const client = useQueryClient()
  const workspace = spaceOf(measurementId)
  const links = useDiagnostics((s) => s.links)
  const used = useQuery({ queryKey: ['names', measurementId], queryFn: () => api.usedNames(measurementId) })
  const files = useQuery({ queryKey: ['names-files', workspace], queryFn: () => api.namesFiles(workspace), staleTime: 0 })
  const ecus = useEcus(measurementId, links)
  async function refresh() {
    // Another recording can get this file by itself when it is opened, so it must be asked again.
    client.removeQueries({ type: 'inactive', predicate: ({ queryKey: [kind, id] }) => ['names', 'diagnostics', 'diagnostic', 'did-signals', 'channels'].includes(String(kind)) && id !== measurementId })
    client.removeQueries({ type: 'inactive', queryKey: ['diagnostics', measurementId] })
    client.removeQueries({ type: 'inactive', queryKey: ['diagnostic', measurementId] })
    await Promise.all([['names', measurementId], ['names-files'], ['diagnostics', measurementId], ['diagnostic', measurementId], ['did-signals', measurementId]].map((queryKey) => client.invalidateQueries({ queryKey })))
    await reloadGroups(measurementId) // the numbers in DIDs are signals
    void forgetResults(measurementId)
  }
  const use = useMutation({
    mutationFn: async (source: File | string) => api.useNames(measurementId, source instanceof File ? (await api.uploadNames(workspace, source)).id : source),
    onSettled: refresh,
  })
  const stop = useMutation({ mutationFn: (x: UsedNames) => api.stopNames(measurementId, x.id), onSettled: refresh })
  const pick = useMutation({
    mutationFn: ({ file, ecu, layer }: { file: string; ecu: number; layer: string | null }) => api.chooseNames(measurementId, file, ecu, layer),
    onSettled: refresh,
  })
  const remove = useMutation({ mutationFn: (x: NamesFile) => api.removeNames(x.id), onSettled: refresh })
  const start = useMutation({
    mutationFn: async () => download(new Blob([csvText(await api.startingNames(measurementId, links))], { type: 'text/csv' }), `${filename.replace(/\.[^.]*$/, '')}_names.csv`),
  })
  const choose = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', accept: TYPES })
    input.onchange = () => { if (input.files?.[0]) use.mutate(input.files[0]) }
    input.click()
  }
  const about = new Map(files.data?.map((x) => [x.id, x]))
  const others = files.data?.filter((x) => !used.data?.some((y) => y.id === x.id)) ?? []
  const busy = use.isPending || stop.isPending || pick.isPending || remove.isPending
  const error = used.error ?? files.error ?? use.error ?? stop.error ?? pick.error ?? remove.error ?? start.error
  return (
    <>
      <p>A file can say what the DIDs and DTCs of your ECUs mean. This can be a description of the ECUs (PDX, ODX-D or CDD), or a CSV file that you write yourself. If several have the same DID or DTC, a CSV file goes first, then PDX and ODX-D, then CDD.</p>
      {!used.data && !used.error && <Spinner label="Loading" />}
      {used.data?.length === 0 && <p className="muted">This recording uses no file yet.</p>}
      {!!used.data?.length && (
        <ul className="names-files" aria-label="Used files">
          {used.data.map((x) => (
            <li key={x.id}>
              <b>{x.filename}</b> <span className="muted small">{about.has(x.id) && namesText(about.get(x.id)!)}</span>
              {mine && <IconButton icon="close" label={`Do not use ${x.filename}`} disabled={busy} onClick={() => stop.mutate(x)} />}
              {x.same_as && <span className="same-as muted small" title="Remove it if it is not the right one: then new recordings do not get it by themselves any more.">Used automatically, as in {x.same_as}</span>}
              {!!about.get(x.id)?.unread && <span className="more muted small">{formatCount(about.get(x.id)!.unread)} parts of this file cannot be read. Their data stay as bytes.</span>}
              {x.layers.length > 0 && ecus.length > 0 && <Layers file={x} ecus={ecus} disabled={!mine || busy} choose={(ecu, layer) => pick.mutate({ file: x.id, ecu, layer })} />}
            </li>
          ))}
        </ul>
      )}
      {mine && others.length > 0 && (
        <>
          <h3>Other files in this workspace</h3>
          <ul className="names-files" aria-label="Other files in this workspace">
            {others.map((x) => (
              <li key={x.id}>
                <b>{x.filename}</b> <span className="muted small">{namesText(x)}, of {new Date(x.created_at).toLocaleDateString()}</span>
                <button type="button" className="link" disabled={busy} onClick={() => use.mutate(x.id)}>Use</button>
                <IconButton icon="trash" label={`Delete ${x.filename}`} disabled={busy} onClick={() => { if (confirm(`Delete “${x.filename}” from this workspace?`)) remove.mutate(x) }} />
              </li>
            ))}
          </ul>
        </>
      )}
      {error && <Notice tone="error">{error.message}</Notice>}
      <footer>
        {busy && <Spinner label={use.isPending ? 'Reading the file' : 'Saving'} />}
        <button type="button" title="A CSV file with the DIDs and DTCs of this recording that no description has. Fill in their names, then choose it here" disabled={start.isPending} onClick={() => start.mutate()}>Save a file to fill in</button>
        {mine && <button type="button" className="primary" disabled={busy} onClick={choose}>Choose file</button>}
      </footer>
    </>
  )
}

/** The ECUs in the recording. They stay while the lists get other names. */
function useEcus(measurementId: string, links: string): Ecu[] {
  const { data } = useQuery({ queryKey: ['diagnostics', measurementId, links], queryFn: () => api.diagnostics(measurementId, links), staleTime: Infinity })
  const [kept, keep] = useState<{ from: Diagnostics; ecus: Ecu[] } | null>(null)
  if (data?.status === 'ready' && data !== kept?.from) keep({ from: data, ecus: ecusOf(data) })
  return kept?.ecus ?? []
}

const AUTOMATIC = ' ' // a name in a file has no blanks

/** Which ECU of the file is this one of the recording, and which variant of it? */
function Layers({ file, ecus, disabled, choose }: { file: UsedNames; ecus: Ecu[]; disabled: boolean; choose: (ecu: number, layer: string | null) => void }) {
  const bases = file.layers.filter((x) => !x.base)
  // A variant whose ECU is not in the file stands for itself.
  const alone = file.layers.filter((x) => x.base && !bases.some((b) => b.name === x.base))
  const text = (x: NamesLayer) => x.title + (x.ids.length ? ` (${x.ids.map((id) => `0x${id.toString(16).toUpperCase()}`).join(', ')})` : '')
  return (
    <table className="names-layers">
      <thead><tr><th scope="col">ECU</th><th scope="col">In this file</th></tr></thead>
      <tbody>
        {ecus.map((ecu) => {
          const choice = Object.entries(file.choices).find(([id]) => ecu.ids.includes(Number(id)))
          const notice = layerNotice(file.layers, ecu, choice?.[1])
          return (
            <tr key={ecu.id}>
              <th scope="row">{ecu.name}</th>
              <td>
                <select aria-label={`${ecu.name} in ${file.filename}`} disabled={disabled} value={choice ? choice[1] : AUTOMATIC} onChange={(e) => choose(choice ? Number(choice[0]) : ecu.id, e.target.value === AUTOMATIC ? null : e.target.value)}>
                  <option value={AUTOMATIC}>Automatic: {layerOf(file.layers, ecu)?.title ?? 'not found'}</option>
                  <option value="">Do not use this file</option>
                  {[...bases, ...alone].map((x) => {
                    const variants = file.layers.filter((v) => v.base === x.name && !alone.includes(x))
                    return variants.length === 0 ? <option key={x.name} value={x.name}>{text(x)}</option> : (
                      <optgroup key={x.name} label={text(x)}>
                        <option value={x.name}>{x.title}, what all variants have</option>
                        {variants.map((v) => <option key={v.name} value={v.name}>{v.title}</option>)}
                      </optgroup>
                    )
                  })}
                </select>
                {notice && <span className="muted small">{notice}</span>}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
