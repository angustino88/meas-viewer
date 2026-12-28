import { FOLDERS, isZip } from '../code/code'

const KNOWN = /\.(mf4|mdf|blf|asc|bs|bytesoup|zip|dbc|arxml|kcd|sym|mp4|m4v|mov|avi|mkv|webm|wmv|mpe?g)$/i
const RECORDING = /\.(mf4|mdf|blf|asc|bs|bytesoup)$/i
const CODE = /\.(c|cc|cpp|cxx|h|hh|hpp|hxx)$/i

/** `code`: the files of a project in C or C++, to import as source code. */
export interface Chosen { files: File[]; code: File[] }

/** A folder or a ZIP with a software project. Not one with recordings, even if it has some code. */
export const isProject = (paths: string[]) => paths.some((x) => CODE.test(x)) && !paths.some((x) => RECORDING.test(x))
export const isSource = (name: string) => CODE.test(name)

/** Recordings and source code among chosen files. A ZIP with a project is one of its own, and only one project is imported at a time. */
export async function sorted(files: File[], folders: File[] = []): Promise<Chosen> {
  const zips = await Promise.all(files.map(async (f) => isZip([f]) && isProject(await namesInZip(f).catch(() => []))))
  if (isProject(folders.map((f) => f.webkitRelativePath))) return { files, code: folders }
  const zip = files.find((_, i) => zips[i])
  return { files: [...files.filter((f) => f !== zip), ...folders.filter(isKnown)], code: zip ? [zip] : [] }
}

const isKnown = (file: File) => KNOWN.test(file.name)
export const droppedWithCode = async (data: DataTransfer) => { const { files, folders } = await read(data); return sorted(files, folders) }
/**
 * Files of a drop, also from folders. In a folder other files are normal and ignored; a
 * single wrong file is kept, so that the user learns why it cannot be used.
 */
export const droppedFiles = async (data: DataTransfer) => { const { files, folders } = await read(data); return [...files, ...folders.filter(isKnown)] }

async function read(data: DataTransfer): Promise<{ files: File[]; folders: File[] }> {
  // Both must be read before the first `await`, afterwards the browser has emptied them.
  const entries = [...data.items].map((item) => item.webkitGetAsEntry?.() ?? null)
  const files = [...data.files]
  if (!entries.some((e) => e?.isDirectory)) return { files, folders: [] }
  const single = await Promise.all(entries.filter((e) => e?.isFile).map((e) => walk(e!)))
  const folders = await Promise.all(entries.filter((e) => e?.isDirectory).map((e) => walk(e!)))
  return { files: single.flat(), folders: folders.flat() }
}

/** With the path in every file, as when a folder is chosen */
async function walk(entry: FileSystemEntry): Promise<File[]> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))
    return [Object.defineProperty(file, 'webkitRelativePath', { value: entry.fullPath.replace(/^\//, '') })]
  }
  if (FOLDERS.has(entry.name)) return []
  const reader = (entry as FileSystemDirectoryEntry).createReader()
  const result: File[] = []
  for (;;) {
    const part = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject))
    if (!part.length) return result // browsers give at most 100 entries at once
    for (const some of await Promise.all(part.map(walk))) result.push(...some)
  }
}

const END = 0x06054b50, ENTRY = 0x02014b50, MOST_LIST = 50_000_000
/** Only the list at the end of a ZIP is read. Nothing for one that is too large for this, or broken: the server says why. */
export async function namesInZip(file: Blob): Promise<string[]> {
  const last = new DataView(await file.slice(Math.max(0, file.size - 65_557)).arrayBuffer())
  let at = last.byteLength - 22
  while (at >= 0 && last.getUint32(at, true) !== END) at--
  if (at < 0) return []
  const size = last.getUint32(at + 12, true), start = last.getUint32(at + 16, true)
  if (start + size > file.size || size > MOST_LIST) return []
  const list = new DataView(await file.slice(start, start + size).arrayBuffer()), text = new TextDecoder(), names: string[] = []
  for (let i = 0; i + 46 <= list.byteLength && list.getUint32(i, true) === ENTRY;) {
    const length = list.getUint16(i + 28, true)
    names.push(text.decode(new Uint8Array(list.buffer, i + 46, Math.min(length, list.byteLength - i - 46))))
    i += 46 + length + list.getUint16(i + 30, true) + list.getUint16(i + 32, true)
  }
  return names
}
