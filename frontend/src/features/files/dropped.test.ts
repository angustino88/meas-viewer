import { expect, test } from 'vitest'
import { droppedWithCode, isProject, namesInZip, sorted } from './dropped'

const names = (files: File[]) => files.map((f) => f.webkitRelativePath || f.name)
// Written with zipfile of Python, with a comment at the end
const CODE = 'UEsDBBQAAAAAAAAAIQAAAAAAAAAAAAAAAAAMAAAAYXNzaXN0L0Zjdy5jUEsDBBQAAAgAAAAAIQAAAAAAAAAAAAAAAAALAAAAYXNzaXN0L8O8LmhQSwECFAMUAAAAAAAAACEAAAAAAAAAAAAAAAAADAAAAAAAAAAAAAAAgAEAAAAAYXNzaXN0L0Zjdy5jUEsBAhQDFAAACAAAAAAhAAAAAAAAAAAAAAAAAAsAAAAAAAAAAAAAAIABKgAAAGFzc2lzdC/DvC5oUEsFBgAAAAACAAIAcwAAAFMAAAALAGFueSBjb21tZW50'
const DRIVES = 'UEsDBBQAAAAAAAAAIQAAAAAAAAAAAAAAAAAMAAAAbW9uZGF5L2EubWY0UEsDBBQAAAAAAAAAIQAAAAAAAAAAAAAAAAAGAAAAdG9vbC5jUEsBAhQDFAAAAAAAAAAhAAAAAAAAAAAAAAAAAAwAAAAAAAAAAAAAAIABAAAAAG1vbmRheS9hLm1mNFBLAQIUAxQAAAAAAAAAIQAAAAAAAAAAAAAAAAAGAAAAAAAAAAAAAACAASoAAAB0b29sLmNQSwUGAAAAAAIAAgBuAAAATgAAAAsAYW55IGNvbW1lbnQ='
const zipOf = (text: string) => new File([Uint8Array.from(atob(text), (x) => x.charCodeAt(0))], 'assist-2.4.zip')
/** As a browser gives it: a folder is an object, a file a text */
type Tree = { [name: string]: Tree | string }
function entry(name: string, of: Tree | string, above = ''): FileSystemEntry {
  const fullPath = `${above}/${name}`
  if (typeof of === 'string') return { isFile: true, isDirectory: false, name, fullPath, file: (done: (f: File) => void) => done(new File([of], name)) } as unknown as FileSystemEntry
  const parts = [Object.entries(of).map(([n, x]) => entry(n, x, fullPath)), []]
  return { isFile: false, isDirectory: true, name, fullPath, createReader: () => ({ readEntries: (done: (e: FileSystemEntry[]) => void) => done(parts.shift()!) }) } as unknown as FileSystemEntry
}
const drop = (tree: Tree) => droppedWithCode({
  items: Object.entries(tree).map(([n, x]) => ({ webkitGetAsEntry: () => entry(n, x) })),
  files: Object.entries(tree).map(([n, x]) => new File([typeof x === 'string' ? x : ''], n)),
} as unknown as DataTransfer)

test('a folder with a project is source code, with its paths', async () => {
  const x = await drop({ 'assist-2.4': { Fcw: { 'Fcw.c': 'a', 'Fcw.h': 'b' }, 'bus.dbc': 'c', '.git': { 'old.c': 'd' } } })
  expect(names(x.code)).toEqual(['assist-2.4/Fcw/Fcw.c', 'assist-2.4/Fcw/Fcw.h', 'assist-2.4/bus.dbc'])
  expect(x.files).toEqual([])
})

test('a folder with recordings is an upload, also with some code in it', async () => {
  const x = await drop({ drives: { 'a.mf4': 'a', 'notes.txt': 'b', 'bus.dbc': 'c', 'tool.c': 'd' } })
  expect(x.files.map((f) => f.name)).toEqual(['a.mf4', 'bus.dbc'])
  expect(x.code).toEqual([])
})

test('a recording next to a folder with a project', async () => {
  const x = await drop({ 'a.mf4': 'a', assist: { 'main.cpp': 'b' } })
  expect([names(x.files), names(x.code)]).toEqual([['a.mf4'], ['assist/main.cpp']])
})

test('single files stay as they are', async () => {
  const x = await drop({ 'a.blf': 'a', 'wrong.docx': 'b', 'main.c': 'c' })
  expect([names(x.files), x.code]).toEqual([['a.blf', 'wrong.docx', 'main.c'], []])
})

test('what is in a ZIP says what it is', async () => {
  const code = zipOf(CODE), drives = zipOf(DRIVES)
  expect(await namesInZip(code)).toEqual(['assist/Fcw.c', 'assist/ü.h'])
  expect(await sorted([drives, code])).toEqual({ files: [drives], code: [code] })
  const broken = [new File([], 'a.zip'), new File(['no ZIP at all, but longer than its end'], 'b.zip'), new File([code.slice(0, 40)], 'c.zip')]
  expect(await sorted(broken)).toEqual({ files: broken, code: [] })
  expect(isProject(['readme.md', 'bus.dbc'])).toBe(false)
})
