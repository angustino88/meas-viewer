/** What can be chosen in a list. `about`: a line below it. `group`: the heading above all that follow each other with the same one */
export interface Option { id: string; title: string; about?: string; tag?: string; group?: string }

/** Those that have all words, in their name, the text below it or their heading */
export function optionsWith(options: Option[], text: string): Option[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  return options.filter((x) => { const all = [x.group, x.title, x.about, x.tag].join(' ').toLowerCase(); return words.every((w) => all.includes(w)) })
}

/** By their headings, as they follow each other. `first`: the number of the first one in the whole list */
export function groupsIn(options: Option[]): { name: string; first: number; some: Option[] }[] {
  const groups: { name: string; first: number; some: Option[] }[] = []
  options.forEach((x, i) => {
    const last = groups.at(-1)
    if (last && last.name === (x.group ?? '')) last.some.push(x)
    else groups.push({ name: x.group ?? '', first: i, some: [x] })
  })
  return groups
}
