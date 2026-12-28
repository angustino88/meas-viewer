/**
 * Makes the documents from the texts and the pictures: node documents.mjs
 *
 *   manual.md        -> build/Meadas-manual.pdf    for reading and printing
 *                       build/Meadas-manual.docx   for the import into Docupedia (Confluence)
 *   presentation.md  -> build/Meadas-presentation.pdf
 *
 * It needs pandoc, and the pictures of pictures.mjs.
 */
import { spawnSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { basename, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { BUILD } from './app.mjs'

const { chromium } = createRequire(import.meta.url)('playwright')
const HERE = import.meta.dirname
const PICTURES = join(BUILD, 'pictures')
const TEXT_MM = 174 // width of the text on a page, as in manual.css
const HIGH_MM = 104 // a higher picture would leave most of a page empty
const MM = 25.4 / 96
const AUTHOR = (process.env.TOOL_AUTHOR ?? '').split(';').map((x) => x.trim()).filter(Boolean).join(' · ') // for the first page, as on the server. Empty: no author
const DATE = new Date().toLocaleDateString('en-GB', { dateStyle: 'long' })

const manual = readFileSync(join(HERE, 'manual.md'), 'utf8')
const presentation = readFileSync(join(HERE, 'presentation.md'), 'utf8')

// ---------------------------------------------------------------- mistakes that nobody would see in the text
const usedIn = (text) => [...text.matchAll(/!\[[^\]]*\]\(([\w-]+)\.png\)/g)].map((m) => m[1])
const problems = []
for (const [file, text] of [['manual.md', manual], ['presentation.md', presentation]]) {
  for (const name of usedIn(text)) if (!existsSync(join(PICTURES, `${name}.png`))) problems.push(`${file} shows ${name}.png, which pictures.mjs has not made`)
}
const used = new Set([...usedIn(manual), ...usedIn(presentation), 'cover', 'cover-wide'])
for (const file of readdirSync(PICTURES)) if (!used.has(basename(file, '.png'))) problems.push(`The picture ${file} is in no document`)
const anchors = new Set([...manual.matchAll(/^#+ .*\{#([\w-]+)[ }]/gm)].map((m) => m[1]))
for (const [, to] of manual.matchAll(/\]\(#([\w-]+)\)/g)) if (!anchors.has(to)) problems.push(`manual.md has a link to #${to}, which no heading has`)
if (problems.length) {
  console.error(problems.join('\n'))
  process.exit(1)
}

function pandoc(input, ...args) {
  const r = spawnSync(process.env.PANDOC ?? 'pandoc', args, { input, cwd: HERE, encoding: 'utf8', maxBuffer: 1 << 28 })
  if (r.error) throw new Error('pandoc is needed: https://pandoc.org/installing.html, or its path in the variable PANDOC')
  if (r.status) throw new Error(r.stderr)
  if (r.stderr) console.warn(r.stderr)
  return r.stdout
}

/** Width and height of a PNG file, as in the page: the pictures have two points for each pixel. */
function sizeOf(name) {
  const png = readFileSync(join(PICTURES, `${name}.png`))
  return [png.readUInt32BE(16) / 2, png.readUInt32BE(20) / 2]
}

/** The text with what both documents need: how large each picture is, its number, and columns as wide as their texts. */
function prepared(text) {
  let number = 0
  const width = (name) => {
    const [w, h] = sizeOf(name)
    const mm = Math.min(w * MM * 0.62, TEXT_MM)
    return Math.round(Math.min(mm, (HIGH_MM * w) / h))
  }
  text = text.replace(/!\[([^\]]*)\]\(([\w-]+)\.png\)/g, (_, caption, name) => `![**Figure ${++number}.** ${caption}](${join(PICTURES, name)}.png){width=${width(name)}mm}`)
  text = text.replace(/^::: (note|tip)$/gm, (_, kind) => `::: {.${kind} custom-style="${kind === 'note' ? 'Note' : 'Tip'}"}`)
  return text.replace(/^(\|.*\|\n)(\|[-|]+\|\n)((?:\|.*\|\n?)+)/gm, (_, head, line, rows) => {
    const cells = (row) => row.trim().slice(1, -1).split(/(?<!\\)\|(?![^`]*`[^`|]*(?:\|[^`|]*)*$)/)
    const all = [head, ...rows.trim().split('\n')].map((row) => row.trim().replace(/`[^`]*`/g, (x) => x.replaceAll('|', '¦')).slice(1, -1).split('|'))
    const columns = cells(line).length
    // A column gets room for its longest text, but a long text can have several lines.
    const wide = Array.from({ length: columns }, (_, i) => Math.min(Math.max(...all.map((row) => (row[i] ?? '').trim().replace(/`[^`]*`/g, (x) => x.replace(/./g, 'xx').slice(0, x.length * 1.3)).replace(/[*]|\]\([^)]*\)/g, '').length), 8), columns > 2 ? 55 : 80))
    const sum = wide.reduce((a, b) => a + b, 0)
    return `${head}|${wide.map((w) => '-'.repeat(Math.max(Math.round((w / sum) * 100), 12))).join('|')}|\n${rows}`
  })
}

const text = prepared(manual)
const format = 'markdown+smart-implicit_figures+implicit_figures'

// ---------------------------------------------------------------- Word: without contents, because Confluence and Word make their own
const docx = join(BUILD, 'Meadas-manual.docx')
pandoc(text.replace('kind: User manual', `${AUTHOR && `author: ${JSON.stringify(`Developed by ${AUTHOR.replace(/[^\p{L}\p{N}\s]/gu, '\\$&')}`)}\n`}date: User manual, ${DATE}`), '-f', format, '-o', docx, '--reference-doc', 'word-template.docx', '--number-sections')

// ---------------------------------------------------------------- PDF
const css = (name) => pathToFileURL(join(HERE, name))
const font = (path) => pathToFileURL(join(HERE, '..', '..', 'frontend', 'node_modules', '@fontsource', path))
const head = (style, title) => `<!doctype html><html lang="en"><meta charset="utf-8"><title>${title}</title>
${['barlow-semi-condensed/400.css', 'barlow-semi-condensed/400-italic.css', 'barlow-semi-condensed/500.css', 'barlow-semi-condensed/600.css', 'michroma/latin-400.css'].map((x) => `<link rel="stylesheet" href="${font(x)}">`).join('\n')}
<link rel="stylesheet" href="${css(style)}">`
const escaped = (text) => text.replace(/[&<>]/g, (x) => `&#${x.charCodeAt(0)};`)
const picture = (name) => pathToFileURL(join(PICTURES, `${name}.png`))

const browser = await chromium.launch()
const page = await browser.newPage()
/** The page as a PDF, and on which page each of these places is. */
async function print(path, places = []) {
  await page.evaluate(() => document.fonts.ready)
  await page.pdf({ path, printBackground: true, preferCSSPageSize: true, tagged: true, outline: true })
  const pdf = await getDocument({ data: new Uint8Array(readFileSync(path)), verbosity: 0 }).promise
  const pages = {}
  for (const name of places) pages[name] = (await pdf.getPageIndex((await pdf.getDestination(name))[0])) + 1
  return { pages, count: pdf.numPages }
}

const body = pandoc(text, '-f', format, '-t', 'html5', '--number-sections', '--section-divs')
const file = join(BUILD, 'manual.html')
writeFileSync(file, `${head('manual.css', 'Meadas, user manual')}
<header class="cover" style="background-image: url('${picture('cover')}')"><h1>Meadas</h1><p class="long">Measurement Data Analysis System</p><p>User manual</p><p class="date">${DATE}</p>${AUTHOR && `<p class="author">Developed by ${escaped(AUTHOR)}</p>`}</header>
<nav id="contents"><p class="title">Contents</p><ol></ol></nav>
${body}`)
await page.goto(pathToFileURL(file).href)
await page.evaluate(() => {
  // The contents, and the number of the page behind each link: paper has no links.
  const list = document.querySelector('#contents ol')
  for (const h of document.querySelectorAll('section > h1, section > h2')) {
    const a = document.createElement('a')
    a.href = `#${h.parentElement.id}`
    a.innerHTML = `<span>${h.innerHTML}</span><i></i><b data-page="${h.parentElement.id}"></b>`
    const li = document.createElement('li')
    li.className = h.tagName
    li.append(a)
    list.append(li)
  }
  for (const a of document.querySelectorAll('section a[href^="#"]')) a.insertAdjacentHTML('beforeend', `<span class="to">, page <b data-page="${a.hash.slice(1)}"></b></span>`)
})
const target = join(BUILD, 'Meadas-manual.pdf')
const places = await page.evaluate(() => [...new Set([...document.querySelectorAll('[data-page]')].map((b) => b.dataset.page))])
let numbers = ''
let made
for (let i = 0; i < 5; i++) {
  made = await print(target, places)
  const now = JSON.stringify(made.pages)
  if (now === numbers) break // the numbers in the text have not moved anything
  numbers = now
  await page.evaluate((pages) => { for (const b of document.querySelectorAll('[data-page]')) b.textContent = pages[b.dataset.page] }, made.pages)
}
console.log(`${basename(target)}: ${made.count} pages`)

// ---------------------------------------------------------------- presentation: a page for each "# "
const slides = presentation.split(/^(?=# )/m).filter((x) => x.startsWith('# ')).map((slide, i) => {
  const [name] = usedIn(slide)
  const words = pandoc(slide.replace(/^!\[.*$/gm, ''), '-f', 'markdown', '-t', 'html5')
  if (!name) return `<section class="cover" style="background-image: url('${picture('cover-wide')}')">${words}</section>`
  const [w, h] = sizeOf(name)
  return `<section class="${w / h > 1.25 ? 'wide' : 'tall'}"><div class="words">${words}</div><div class="shot"><img src="${picture(name)}" alt=""></div><footer><span>Meadas</span><b>${i + 1}</b></footer></section>`
})
const show = join(BUILD, 'presentation.html')
writeFileSync(show, `${head('presentation.css', 'Meadas')}\n${slides.join('\n')}`)
await page.goto(pathToFileURL(show).href)
const lost = await page.evaluate(() => [...document.querySelectorAll('section')].filter((s) => s.scrollHeight > s.clientHeight + 1).map((s) => s.querySelector('h1').textContent))
if (lost.length) throw new Error(`Too much text on the page ${lost.join(', ')}`)
const shown = await print(join(BUILD, 'Meadas-presentation.pdf'))
if (shown.count !== slides.length) throw new Error(`${slides.length} pages of the presentation have become ${shown.count}`)
console.log(`Meadas-presentation.pdf: ${shown.count} pages`)
await browser.close()
for (const x of ['Meadas-manual.pdf', 'Meadas-manual.docx', 'Meadas-presentation.pdf']) console.log(`${x}: ${(statSync(join(BUILD, x)).size / 1e6).toFixed(1)} MB`)
