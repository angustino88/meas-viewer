/** Scrolls sideways to the marked bytes of a row. Time, ID and message stay in place and cover what is below them. */
export function revealBytes(body: HTMLElement, row: Element) {
  const mark = row.querySelector('.byte-found')?.getBoundingClientRect()
  const covered = row.querySelector('.trace-id')?.getBoundingClientRect()
  if (!mark || !covered) return
  const end = body.getBoundingClientRect().left + body.clientWidth
  if (mark.left < covered.right) body.scrollLeft -= covered.right - mark.left + 20
  else if (mark.right > end) body.scrollLeft += Math.min(mark.right - end + 20, mark.left - covered.right - 20)
}
