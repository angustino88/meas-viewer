import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { NamesFile, UsedNames } from '../../api/types'
import { download } from '../../shared/download'
import { Dialog, IconButton, Notice, Spinner } from '../../shared/ui'
import { spaceOf } from '../spaces/spaces'
import { csvText } from './busTable'
import { namesText, useDiagnostics } from './diagnostics'

interface Props { measurementId: string; filename: string; mine: boolean }

/** Which CSV files say what the DIDs and DTCs of this recording mean. */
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
  async function refresh() {
    // Another recording can get this file by itself when it is opened, so it must be asked again.
    client.removeQueries({ type: 'inactive', predicate: ({ queryKey: [kind, id] }) => ['names', 'diagnostics', 'diagnostic'].includes(String(kind)) && id !== measurementId })
    client.removeQueries({ type: 'inactive', queryKey: ['diagnostics', measurementId] })
    client.removeQueries({ type: 'inactive', queryKey: ['diagnostic', measurementId] })
    await Promise.all([['names', measurementId], ['names-files'], ['diagnostics', measurementId], ['diagnostic', measurementId]].map((queryKey) => client.invalidateQueries({ queryKey })))
  }
  const use = useMutation({
    mutationFn: async (source: File | string) => api.useNames(measurementId, source instanceof File ? (await api.uploadNames(workspace, source)).id : source),
    onSettled: refresh,
  })
  const stop = useMutation({ mutationFn: (x: UsedNames) => api.stopNames(measurementId, x.id), onSettled: refresh })
  const remove = useMutation({ mutationFn: (x: NamesFile) => api.removeNames(x.id), onSettled: refresh })
  const start = useMutation({
    mutationFn: async () => download(new Blob([csvText(await api.startingNames(measurementId, links))], { type: 'text/csv' }), `${filename.replace(/\.[^.]*$/, '')}_names.csv`),
  })
  const choose = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', accept: '.csv' })
    input.onchange = () => { if (input.files?.[0]) use.mutate(input.files[0]) }
    input.click()
  }
  const about = new Map(files.data?.map((x) => [x.id, x]))
  const others = files.data?.filter((x) => !used.data?.some((y) => y.id === x.id)) ?? []
  const busy = use.isPending || stop.isPending || remove.isPending
  const error = used.error ?? files.error ?? use.error ?? stop.error ?? remove.error ?? start.error
  return (
    <>
      <p>A CSV file can say what the DIDs and DTCs of your ECUs mean: their names, the length of the data, and units. The standard has only a few of them.</p>
      {!used.data && !used.error && <Spinner label="Loading" />}
      {used.data?.length === 0 && <p className="muted">This recording uses no file yet.</p>}
      {!!used.data?.length && (
        <ul className="names-files" aria-label="Used files">
          {used.data.map((x) => (
            <li key={x.id}>
              <b>{x.filename}</b> <span className="muted small">{about.has(x.id) && namesText(about.get(x.id)!)}</span>
              {mine && <IconButton icon="close" label={`Do not use ${x.filename}`} disabled={busy} onClick={() => stop.mutate(x)} />}
              {x.same_as && <span className="same-as muted small" title="Remove it if it is not the right one: then new recordings do not get it by themselves any more.">Used automatically, as in {x.same_as}</span>}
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
        {busy && <Spinner label="Reading the file" />}
        <button type="button" title="A CSV file with all DIDs and DTCs of this recording. Fill in their names, then choose it here" disabled={start.isPending} onClick={() => start.mutate()}>Save a file to fill in</button>
        {mine && <button type="button" className="primary" disabled={busy} onClick={choose}>Choose CSV file</button>}
      </footer>
    </>
  )
}
