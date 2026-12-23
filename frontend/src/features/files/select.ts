/** Selects one file or removes it, and with Shift all from the last one that was clicked. `ids` is the list as it is shown. */
export function toggle(chosen: ReadonlySet<string>, ids: string[], id: string, on: boolean, last: string | null, shift: boolean): Set<string> {
  const [from, to] = [ids.indexOf(shift && last !== null ? last : id), ids.indexOf(id)]
  const range = from < 0 ? [id] : ids.slice(Math.min(from, to), Math.max(from, to) + 1)
  const next = new Set(chosen)
  for (const x of range) if (on) next.add(x); else next.delete(x)
  return next
}
