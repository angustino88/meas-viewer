import type { Group, SavedDisplay } from '../../api/types'
import { findSignal } from './compare'
import { apply, createComputed, parseDisplay } from './display'
import { forgetResults, reloadGroups } from './groups'
import { applyPanels, parsePanels, refsOf } from './panels'
import { useLayout } from './shortcuts'

const listOf = (names: string[]) => `${names.slice(0, 8).join(', ')}${names.length > 8 ? ` and ${names.length - 8} more` : ''}`

/** Opens a saved display, with its computed signals if the user may create them. Without signals, the graph stays.
 * Returns the names of signals that were not found. */
export async function openDisplay(saved: SavedDisplay, measurementId: string, groups: Group[], mine: boolean, stopped = () => false, bySelf = false): Promise<string[] | null> {
  const display = parseDisplay(saved.content)
  if (!display) throw new Error('This display was saved by a newer version and cannot be opened.')
  const panels = parsePanels((saved.content as { panels?: unknown }).panels)
  // Nobody has asked for these identifiers here, and they would switch off that the ECUs are found automatically.
  if (bySelf && panels.diagnostics) panels.diagnostics.links = ''
  const now = mine ? await createComputed(display, measurementId, groups, () => reloadGroups(measurementId), refsOf(panels)) : groups
  if (now !== groups) forgetResults(measurementId)
  if (stopped()) return null // another recording is open by now
  const missing = [...new Set([...(display.panes.length ? apply(display, now) : []), ...applyPanels(panels, now)])]
  useLayout.setState({ displays: false, notice: missing.length ? `Not found: ${listOf(missing)}.` : null })
  return missing
}

/** The standard display of the workspace, for a recording that this person has not used yet. False: it does not fit. */
export async function openStandard(displays: SavedDisplay[], measurementId: string, groups: Group[], mine: boolean, stopped: () => boolean): Promise<boolean> {
  const standard = displays.find((d) => d.standard)
  const wanted = standard && parseDisplay(standard.content)
  if (!wanted) return false
  const refs = wanted.panes.flatMap((p) => p.signals)
  if (refs.length && !refs.some((ref) => findSignal(ref, groups))) return false
  const missing = await openDisplay(standard, measurementId, groups, mine, stopped, true)
  if (!missing) return false
  useLayout.setState(missing.length
    ? { notice: `The standard display “${standard.name}” was opened. Not found: ${listOf(missing)}.` }
    : { toast: `Opened the standard display “${standard.name}”` })
  return true
}
