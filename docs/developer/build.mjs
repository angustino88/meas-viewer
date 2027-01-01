/**
 * The page for developers, as one file for the browser: node docs/developer/build.mjs
 * It needs pandoc. `--check` only looks whether what the text names is still there, and needs nothing but Node. GitHub does it
 * for every pull request.
 */
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, normalize, relative } from 'node:path'

const HERE = import.meta.dirname
const ROOT = join(HERE, '..', '..')
const read = (...path) => readFileSync(join(ROOT, ...path), 'utf8')
const text = readFileSync(join(HERE, 'README.md'), 'utf8')
const prose = text.replace(/^ *```[\s\S]*?^ *```$/gm, '')

/** As GitHub makes them from a heading */
const anchorsOf = (markdown) => new Set([...markdown.matchAll(/^#+ (.+)$/gm)].map(([, x]) => x.toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-')))
/** A name of a file or folder of the project, from its top. `pictures/…` and folders with data are none. */
const isPath = (x) => /^(backend|frontend|docs|infra)\/[\w./-]+$/.test(x) || /^(\.env\.example|docker-compose\.\w+\.yml)$/.test(x)

/** Only there after the first steps */
const MADE = new Set(['backend/data', 'docs/developer/build'])

const problems = []
for (const [, x] of prose.matchAll(/`([^`\n]+)`/g)) if (isPath(x) && !MADE.has(x) && !existsSync(join(ROOT, x))) problems.push(`${x} does not exist`)
for (const [, to] of prose.matchAll(/\]\(([^)\s]+)\)/g)) {
  if (/^https?:/.test(to)) continue
  const [file, anchor] = to.split('#')
  const path = join(HERE, file || 'README.md')
  if (!existsSync(path)) problems.push(`The link ${to} leads to no file`)
  else if (anchor && !anchorsOf(readFileSync(path, 'utf8')).has(anchor)) problems.push(`The link ${to} leads to no heading`)
}
const tables = new Set([...read('backend/app/domain/models.py').matchAll(/__tablename__ = "(\w+)"/g)].map((m) => m[1]))
const groups = prose.match(/\| Group \| Tables \|\n([\s\S]*?)\n\n/)?.[1] ?? ''
for (const [, x] of groups.matchAll(/`(\w+)`/g)) if (!tables.has(x) && ![...tables].some((t) => x.endsWith('_') && t.startsWith(x))) problems.push(`There is no table ${x}`)
// The first steps are also in the main README. Only one of them would be changed.
const develop = read('README.md').match(/^## Develop$([\s\S]*?)^### /m)?.[1] ?? ''
const start = text.match(/^## Start on your PC$([\s\S]*?)^## /m)?.[1] ?? ''
for (const [, block] of start.matchAll(/^```bash\n([\s\S]*?)^```$/gm)) for (const line of block.trim().split('\n')) if (!develop.split('\n').includes(line)) problems.push(`Not in README.md, Develop: ${line}`)
// Every setting of .env has one row that says how to choose it, with the value that counts without it.
const settings = text.match(/^## Settings$([\s\S]*?)^## /m)?.[1] ?? ''
const rows = [...settings.matchAll(/^\| `([A-Z][A-Z0-9_]+)` \| [^|]+ \| ([^|]+) \| [^|]+ \|$/gm)].map(([, name, value]) => [name, value.replace(/^`(.*)`$/, '$1')])
const example = new Map([...read('.env.example').matchAll(/^([A-Z][A-Z0-9_]+)=(.*)$/gm)].map(([, name, value]) => [name, value.replace(/^'(.*)'$/, '$1')]))
const compose = read('docker-compose.dev.yml') + read('infra/https.yml')
const used = new Map([...compose.matchAll(/\$\{([A-Z][A-Z0-9_]+):([-?])([^}]*)\}/g)].map(([, name, kind, value]) => [name, kind === '-' ? value : null]))
for (const name of new Set([...example.keys(), ...used.keys()])) {
  const found = rows.filter(([x]) => x === name)
  if (found.length !== 1) problems.push(`Settings has ${found.length} rows for ${name}, and not one`)
  if (!example.has(name)) problems.push(`${name} is in no line of .env.example`)
  else if (example.get(name) && used.get(name) && used.get(name) !== example.get(name)) problems.push(`${name} is ${example.get(name)} in .env.example, and ${used.get(name)} without it`)
  for (const [, value] of found) if (!(value === 'Required' ? !used.get(name) : value === (example.get(name) || 'Empty'))) problems.push(`Settings says ${value} for ${name}, and .env.example says ${example.get(name) || 'nothing'}`)
}
for (const [name] of rows) if (!example.has(name) && !used.has(name)) problems.push(`There is no setting ${name}`)
const config = read('backend/app/core/config.py')
for (const [, name] of settings.matchAll(/^\| `([A-Z][A-Z0-9_]+)` \| [^|]+ \| [^|]+ \|$/gm)) if (!config.includes(`\n    ${name.toLowerCase()}: `)) problems.push(`config.py has no ${name}`)
if (problems.length) {
  console.error(`docs/developer/README.md is not right any more:\n\n${problems.map((x) => `  ${x}`).join('\n')}`)
  process.exit(1)
}
console.log('The page for developers only names what is there.')
if (process.argv.includes('--check')) process.exit()

const [CODE] = text.match(/https:\/\/github\.com\/[\w-]+\/[\w-]+/)
/** Its page on GitHub */
const online = (path) => `${CODE}/${statSync(join(ROOT, path)).isDirectory() ? 'tree' : 'blob'}/main/${path}`

let body = execFileSync(process.env.PANDOC ?? 'pandoc', ['-f', 'gfm', '-t', 'html5', '--section-divs', '--wrap=none', '--no-highlight'], { input: text.replace(/^Contents: [\s\S]*?\n\n/m, ''), encoding: 'utf8', maxBuffer: 1 << 28 })
const title = body.match(/<h1[^>]*>(.*?)<\/h1>/)[1]
const intro = body.match(/<\/h1>\s*(<p>[\s\S]*?<\/p>)/)[1]
body = body.slice(body.indexOf(intro) + intro.length).replace(/<\/section>\s*$/, '')
const withLinks = (html) => html
  .replace(/href="(?!https?:|#)([^"#]+)(#[^"]*)?"/g, (_, file, anchor = '') => `href="${online(relative(ROOT, normalize(join(HERE, file))))}${anchor}"`)
  .replace(/<code>([^<]+)<\/code>/g, (all, x) => (isPath(x) && existsSync(join(ROOT, x)) ? `<a class="file" href="${online(x)}"><code>${x.replaceAll('/', '/<wbr>')}</code></a>` : all))
  .replace(/<code>([A-Z0-9]+(?:_[A-Z0-9]+)+)<\/code>/g, (_, x) => `<code>${x.replaceAll('_', '_<wbr>')}</code>`)
body = withLinks(body)
  .replace(/<p><img src="([^"]+)" alt="([^"]*)" \/><\/p>|<figure>\s*<img src="([^"]+)" alt="([^"]*)" \/>[\s\S]*?<\/figure>/g, (_, a, b, c, d) => `<div class="picture" tabindex="0" role="group" aria-label="${b ?? d}"><img src="data:image/png;base64,${readFileSync(join(HERE, a ?? c)).toString('base64')}" alt="${b ?? d}"></div>`)
  .replace(/<table>([\s\S]*?)<\/table>/g, (_, table) => {
    // On a phone, each row is a block. Then a cell says itself what it is.
    const heads = [...table.matchAll(/<th(?: [^>]*)?>([\s\S]*?)<\/th>/g)].map((m) => m[1].replace(/<[^>]+>/g, ''))
    return `<table class="c${heads.length}">${table.replace(/<colgroup>[\s\S]*?<\/colgroup>/, '').replace(/<tr[^>]*>([\s\S]*?)<\/tr>/g, (row) => {
      let i = 0
      return row.replace(/<td[^>]*>/g, () => `<td data-name="${heads[i++]}">`)
    })}</table>`
  })
  .replace(/<pre[^>]*><code>/g, '<div class="commands"><button type="button">Copy</button><pre tabindex="0"><code>').replace(/<\/code><\/pre>/g, '</code></pre></div>')
const sections = [...body.matchAll(/<section id="([^"]+)" class="level2"[^>]*>\s*<h2[^>]*>(.*?)<\/h2>/g)]
const html = readFileSync(join(HERE, 'page.html'), 'utf8')
  .replaceAll('{{title}}', title)
  .replace('{{intro}}', () => withLinks(intro))
  .replace('{{contents}}', () => sections.map(([, id, name]) => `<a href="#${id}">${name}</a>`).join('\n'))
  .replace('{{body}}', () => body)
const target = join(HERE, 'build', 'meadas-for-developers.html')
mkdirSync(dirname(target), { recursive: true })
writeFileSync(target, html)
console.log(`${relative(ROOT, target)}: ${Math.round(html.length / 1000)} kB`)
