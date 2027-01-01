/**
 * Starts Meadas on this computer for the pictures of the manual: the API, the web pages, stand-ins for the login of
 * Microsoft, for the AI, for Jira and for the mail server. Everything is in one folder, and nothing real is touched or asked.
 */
import { spawn } from 'node:child_process'
import { createWriteStream, existsSync } from 'node:fs'
import { createConnection } from 'node:net'
import { join } from 'node:path'
import { startAi } from './ai.mjs'

export const BUILD = join(import.meta.dirname, 'build')
export const WORK = join(BUILD, 'work')
export const ROOT = join(import.meta.dirname, '..', '..')
export const WEB = 'http://localhost:5173'
export const API = `${WEB}/api/v1`
const PORTS = { api: 8000, web: 5173, login: 8765, ai: 8766, jira: 8767, mail: 8025 }
export const JIRA = `http://localhost:${PORTS.jira}`

/** The Python that has the packages of the backend. */
function python() {
  if (process.env.PYTHON) return process.env.PYTHON
  const own = ['bin/python', 'Scripts/python.exe'].map((x) => join(ROOT, 'backend', '.venv', x)).find(existsSync)
  return own ?? 'python'
}
export const PYTHON = python()

const answers = (port) => new Promise((done) => {
  const s = createConnection({ port, host: 'localhost' })
  s.once('connect', () => { s.destroy(); done(true) }).once('error', () => done(false))
})

async function until(check, what, seconds = 60) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end;) {
    if (await check()) return
    await new Promise((done) => setTimeout(done, 200))
  }
  throw new Error(`${what} did not start. See the logs in the folder of the pictures.`)
}

export function run(command, args, options = {}) {
  return new Promise((done, fail) => {
    spawn(command, args, { stdio: 'inherit', ...options })
      .once('error', fail).once('exit', (code) => (code ? fail(new Error(`${command} ${args.join(' ')} ended with ${code}`)) : done()))
  })
}

/** `folder` holds the database, the recordings and the logs. Returns a function that stops everything. */
export async function start(folder) {
  for (const [name, port] of Object.entries(PORTS)) {
    if (await answers(port)) throw new Error(`Port ${port} (${name}) is in use. Stop the program that uses it first.`)
  }
  const backend = join(ROOT, 'backend')
  const env = {
    ...process.env,
    DATABASE_URL: `sqlite:///${join(folder, 'app.db').replaceAll('\\', '/')}`,
    DATA_DIR: join(folder, 'data'),
    AAD_AUTHORITY: `http://localhost:${PORTS.login}`,
    AAD_CLIENT_ID: 'dev-client',
    AAD_TENANT_ID: '00000000-0000-0000-0000-000000000001',
    COOKIE_SECURE: 'false',
    ADMINS: '["ann@example.com"]',
    JOB_BACKEND: 'thread',
    DISK_WARN_PERCENT: '100', // the disk of this computer is not the topic
    DISK_BLOCK_PERCENT: '100',
    AI_BASE_URL: `http://localhost:${PORTS.ai}/v1`,
    AI_MODEL: 'example-model',
    AI_API_KEY: '',
    AI_PROVIDERS: JSON.stringify([{ name: 'Example AI', url: 'https://api.example.com/v1', model: 'example-model-large' }]), // never asked
    COPILOT_CLIENT_ID: '', // its picture has a made answer, see scenes.mjs
    AI_DAY_TOKENS: '1000000',
    AI_SOURCE_CODE: 'server',
    JIRA_URL: JIRA,
    TOKEN_KEY: 'a-made-up-key-only-for-the-pictures-of-the-manual',
    EMAIL_HOST: 'localhost',
    EMAIL_PORT: String(PORTS.mail),
    EMAIL_USE_TLS: 'false',
    DEFAULT_FROM_EMAIL: 'Meadas <meadas@example.com>',
    PUBLIC_URL: WEB,
    TOOL_AUTHOR: 'Alex Example; Sam Example', // invented like all people, whatever this computer has set
    NO_PROXY: 'localhost,127.0.0.1',
    no_proxy: 'localhost,127.0.0.1',
    TZ: 'UTC',
  }
  const running = []
  const launch = (name, command, args, cwd) => {
    const log = createWriteStream(join(folder, `${name}.log`))
    const child = spawn(command, args, { cwd, env, stdio: ['ignore', 'pipe', 'pipe'] })
    child.stdout.pipe(log)
    child.stderr.pipe(log)
    running.push(child)
  }
  const ai = startAi(PORTS.ai)
  const stop = () => { ai.close(); for (const child of running) child.kill() }
  try {
    await run(PYTHON, ['-m', 'alembic', 'upgrade', 'head'], { cwd: backend, env, stdio: 'ignore' }).catch(() => {
      throw new Error(`${PYTHON} cannot start the backend. Install it as README.md says under “Develop”, or name its Python in the variable PYTHON.`)
    })
    launch('login', PYTHON, ['-m', 'tests.fake_entra'], backend)
    launch('mail', PYTHON, ['-m', 'tests.fake_smtp', join(folder, 'mail.html')], backend)
    launch('jira', PYTHON, ['-m', 'tests.fake_jira'], backend)
    launch('api', PYTHON, ['-m', 'uvicorn', 'app.main:app', '--port', String(PORTS.api)], backend)
    launch('web', process.execPath, [join('node_modules', 'vite', 'bin', 'vite.js'), '--port', String(PORTS.web), '--strictPort'], join(ROOT, 'frontend'))
    await Promise.all(Object.entries(PORTS).map(([name, port]) => until(() => answers(port), name)))
  } catch (e) {
    stop()
    throw e
  }
  return stop
}
