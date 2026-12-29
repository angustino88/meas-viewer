import { useEffect, useSyncExternalStore } from 'react'
import type { Group } from '../../api/types'
import { Icon, IconButton } from '../../shared/ui'
import { useReadsCode, useSpaces } from '../spaces/spaces'
import { useLayout } from '../workspace/shortcuts'
import { putBeside, showInCode, useCode, useCodeChoice, useCodeWindow } from './code'
import { CodeDialog, Content } from './CodeDialog'

const wide = matchMedia('(min-width: 1100px)') // else there is no room for the graph and the code
const onWide = (changed: () => void) => { wide.addEventListener('change', changed); return () => wide.removeEventListener('change', changed) }
/** Whether the code is next to the graph now */
export function useCodeBeside(): boolean {
  const { view, beside, place } = useCodeWindow()
  return useSyncExternalStore(onWide, () => wide.matches) && beside && !!view && !!place
}
const close = () => useCodeWindow.setState({ view: null })
const stay = () => {}

/** The source code of the open recording, over the page. The assistant opens it, and the properties of a signal. */
export function CodeWindow({ recording, workspace, groups, mine }: { recording: string; workspace: string; groups: Group[]; mine: boolean }) {
  const { view, opened } = useCodeWindow()
  const beside = useCodeBeside()
  const name = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  const reads = useReadsCode(workspace, mine)
  useEffect(() => {
    useCodeWindow.setState({ place: reads ? { recording, workspace } : null })
    // Next to the graph, it is still there when another file is shown.
    return () => useCodeWindow.setState((x) => ({ view: x.beside && x.view ? { show: 'last' } : null, place: null }))
  }, [reads, recording, workspace])
  return reads && !beside && <CodeDialog key={opened} space={{ id: workspace, name }} edit={mine} open={!!view} onClose={close} start={view ?? undefined} recording={{ id: recording, groups, close }} />
}

/** The same next to the graph */
export function CodePane({ recording, workspace, groups, mine }: { recording: string; workspace: string; groups: Group[]; mine: boolean }) {
  const { view, opened } = useCodeWindow()
  const name = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  return (
    <section className="code-pane" aria-label="Source code">
      <header>
        <h2>Source code</h2>
        <IconButton icon="outside" label="Show it in a window" onClick={() => putBeside(false)} />
        <IconButton icon="close" label="Close the source code" onClick={close} />
      </header>
      <Content key={opened} space={workspace} name={name} edit={mine} start={view ?? undefined} recording={{ id: recording, groups, close: stay }} />
    </section>
  )
}

/** From a signal to its variable, in the version that was used last, or the newest one */
export function ShowInCode({ signal }: { signal: { id: string; name: string } }) {
  const place = useCodeWindow((x) => x.place)
  return place && <Button signal={signal} {...place} />
}

function Button({ signal, recording, workspace }: { signal: { id: string; name: string }; recording: string; workspace: string }) {
  const { data } = useCode(workspace)
  const chosen = useCodeChoice((x) => x[workspace])
  const version = data?.find((x) => chosen?.includes(x.id)) ?? data?.[0]
  return version && <button type="button" className="style-find" title={`What sets it, and what uses it, in ${version.project} ${version.version}`} onClick={() => { useLayout.setState({ styling: null }); void showInCode(version, recording, signal) }}><Icon name="code" size={14} /> Show in the source code</button>
}
