const KNOWN = /\.(mf4|mdf|blf|asc|bs|bytesoup|zip|dbc|arxml|kcd|sym|mp4|m4v|mov|avi|mkv|webm|wmv|mpe?g)$/i

/**
 * Files of a drop, also from folders. In a folder other files are normal and ignored; a
 * single wrong file is kept, so that the user learns why it cannot be used.
 */
export async function droppedFiles(data: DataTransfer): Promise<File[]> {
  // Both must be read before the first `await`, afterwards the browser has emptied them.
  const entries = [...data.items].map((item) => item.webkitGetAsEntry?.() ?? null)
  const files = [...data.files]
  if (!entries.some((e) => e?.isDirectory)) return files
  const found = await Promise.all(entries.map((e) => (e ? walk(e, true) : [])))
  return found.flat()
}

async function walk(entry: FileSystemEntry, top = false): Promise<File[]> {
  if (entry.isFile) {
    if (!top && !KNOWN.test(entry.name)) return []
    return [await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))]
  }
  const reader = (entry as FileSystemDirectoryEntry).createReader()
  const result: File[] = []
  for (;;) {
    const part = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject))
    if (!part.length) return result // browsers give at most 100 entries at once
    for (const e of part) result.push(...(await walk(e)))
  }
}
