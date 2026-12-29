import { useEffect } from 'react'
import type { Group } from '../../api/types'
import { Icon } from '../../shared/ui'
import { useReadsCode, useSpaces } from '../spaces/spaces'
import { useLayout } from '../workspace/shortcuts'
import { showInCode, useCode, useCodeChoice, useCodeWindow } from './code'
import { CodeDialog } from './CodeDialog'

/** The source code next to the open recording. The assistant opens it, and the properties of a signal. */
export function CodeWindow({ recording, workspace, groups, mine }: { recording: string; workspace: string; groups: Group[]; mine: boolean }) {
  const { view } = useCodeWindow()
  const name = useSpaces().data?.find((w) => w.id === workspace)?.name ?? 'this workspace'
  const reads = useReadsCode(workspace, mine)
  const close = () => useCodeWindow.setState({ view: null })
  useEffect(() => {
    useCodeWindow.setState({ place: reads ? { recording, workspace } : null })
    return () => useCodeWindow.setState({ view: null, place: null })
  }, [reads, recording, workspace])
  return reads && <CodeDialog space={{ id: workspace, name }} edit={mine} open={!!view} onClose={close} start={view ?? undefined} recording={{ id: recording, groups, close }} />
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
  return version && <button type="button" className="style-find" title={`What sets it, and what uses it, in ${version.project} ${version.version}`} onClick={() => { useLayout.setState({ styling: null }); void showInCode(version, recording, signal) }}><Icon name="command" size={14} /> Show in the source code</button>
}
