import { measureElement, type Virtualizer } from '@tanstack/react-virtual'

/**
 * The height of a row in the list. A hidden row is 0 high: the trace stays in the page while another tab is open.
 * It keeps its height then. Otherwise more and more rows of 0 would fit into the list, until React gives up.
 */
export function rowHeight(row: HTMLElement, entry: ResizeObserverEntry | undefined, list: Virtualizer<HTMLDivElement, HTMLElement>): number {
  const index = list.indexFromElement(row)
  return measureElement(row, entry, list) || list.measurementsCache[index]?.size || list.options.estimateSize(index)
}
