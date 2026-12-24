/**
 * Fails when the tool was changed and its manual was not: node check.mjs [base, usually origin/main]
 *
 * Not every change can be seen by the user. Then a commit message or the description of the pull request says so, in a
 * line of its own with the reason:  Docs: not needed, only faster
 */
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

const base = process.argv[2] ?? 'origin/main'
const git = (...args) => execFileSync('git', args, { cwd: join(import.meta.dirname, '..', '..'), encoding: 'utf8' })

const since = git('merge-base', base, 'HEAD').trim()
const changed = git('diff', '--name-only', '-z', since, 'HEAD').split('\0').filter(Boolean)
const tool = changed.filter((x) => /^(frontend\/src|backend\/app)\//.test(x) && !/\.test\.tsx?$/.test(x))
const manual = changed.filter((x) => ['docs/manual/manual.md', 'docs/manual/scenes.mjs'].includes(x))
const said = `${git('log', '--format=%B', `${since}..HEAD`)}\n${process.env.PR_BODY ?? ''}`
// With a reason: only "Docs: not needed" is not enough.
const reason = said.match(/^[ \t]*Docs: not needed\b[ \t,.:–-]*([^\s,.:–-].*)$/im)?.[1].trim()

if (!tool.length) console.log('The tool was not changed.')
else if (manual.length) console.log(`The manual was changed with the tool: ${manual.join(', ')}`)
else if (reason) console.log(`The manual needs no change: ${reason}`)
else {
  console.error(`The tool was changed, but not its manual:

${tool.slice(0, 20).map((x) => `  ${x}`).join('\n')}${tool.length > 20 ? `\n  and ${tool.length - 20} more` : ''}

Change the text in docs/manual/manual.md, and the pictures in docs/manual/scenes.mjs. docs/manual/README.md says how.
If users do not notice this change, write the reason into a commit message or the description of the pull request:

  Docs: not needed, <reason>`)
  process.exit(1)
}
