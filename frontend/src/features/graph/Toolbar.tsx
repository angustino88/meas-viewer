import { IconButton, type IconName } from '../../shared/ui'
import { type Command, hint, run } from '../workspace/shortcuts'
import { useWorkspace } from '../workspace/store'
import { BaseMenu } from './BaseMenu'
import { GridMenu } from './GridMenu'
import { dataTime } from './scaling'

export const Tool = ({ icon, command, disabled }: { icon: IconName; command: Command; disabled?: boolean }) => (
  <IconButton icon={icon} label={hint(command)} disabled={disabled} onClick={() => run(command)} />
)

const Choice = ({ command, on, children }: { command: Command; on: boolean; children: string }) => (
  <button type="button" aria-pressed={on} title={hint(command)} onClick={() => run(command)}>{children}</button>
)

/** What changes the drawing. What has to do with the time of the probes is in the player below. */
export function Toolbar() {
  const state = useWorkspace()
  const { panes, probeCount, history, samples, active, axisMode, single, show } = state
  const { stack, overlay } = useWorkspace.getState()
  const empty = !panes.length
  const shared = panes.length === 1 && panes[0]!.signals.length > 1
  const separate = !empty && panes.every((p) => p.signals.length === 1)
  return (
    <div className="toolbar" role="toolbar" aria-label="Graph tools">
      <div className="tool-group">
        <Tool icon="undo" command="undo" disabled={!history.length} />
        <Tool icon="zoomIn" command="zoomIn" />
        <Tool icon="zoomOut" command="zoomOut" />
        <Tool icon="fitY" command="fit" />
        <Tool icon="target" command="data" disabled={!dataTime(state)} />
        <Tool icon="stack" command="stack" disabled={empty || separate} />
        <Tool icon="home" command="home" />
      </div>
      <div className="segmented" role="group" aria-label="Axes that zoom and fit change">
        <Choice command="x" on={axisMode === 'x'}>X</Choice>
        <Choice command="y" on={axisMode === 'y'}>Y</Choice>
        <Choice command="xy" on={axisMode === 'xy'}>XY</Choice>
      </div>
      <div className="segmented" role="group" aria-label="Signals that zoom and fit change">
        <Choice command="single" on={single}>Selected</Choice>
        <Choice command="multi" on={!single}>All</Choice>
      </div>
      <div className="segmented" role="group" aria-label="Lanes">
        <button type="button" aria-pressed={separate} title={hint('lanes')} onClick={stack}>Lanes</button>
        <button type="button" aria-pressed={shared} title={hint('lanes')} onClick={overlay}>One lane</button>
      </div>
      <div className="segmented" role="group" aria-label="Probes">
        <Choice command="cursor" on={probeCount === 1}>1 probe</Choice>
        <Choice command="cursors" on={probeCount === 2}>2 probes</Choice>
      </div>
      <div className="tool-group">
        <IconButton icon="only" className={show === 'only' ? 'on' : ''} aria-pressed={show === 'only'} label={hint('only')} disabled={!active} onClick={() => run('only')} />
        <IconButton icon="dots" className={samples ? 'on' : ''} aria-pressed={samples} label={hint('marks')} onClick={() => run('marks')} />
        <GridMenu />
        <BaseMenu disabled={empty} />
      </div>
      <span className="spacer" />
      <div className="tool-group">
        <Tool icon="bookmark" command="bookmark" />
        <Tool icon="camera" command="image" disabled={empty} />
        <Tool icon="video" command="video" disabled={empty} />
      </div>
    </div>
  )
}
