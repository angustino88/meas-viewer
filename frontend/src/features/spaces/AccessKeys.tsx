import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useState } from 'react'
import { api } from '../../api/client'
import type { AccessKey, NewAccessKey, Workspace } from '../../api/types'
import { copyText } from '../../shared/clipboard'
import { Dialog, Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { ago } from '../account/notifications'
import { useMay } from '../teams/state'
import { TeamsOnly } from '../teams/TeamWindow'
import { commandsFor, date, LASTS, PROGRAM, stateOf, type System, SYSTEMS, systemOf } from './accessKeys'

const TONES = { bad: 'error-text', soon: 'warned', good: '' }

/** Keys with which programs upload to a workspace. The owner sees all of them, and others their own ones. */
export function AccessKeysDialog({ space, open, onClose }: { space: Workspace; open: boolean; onClose: () => void }) {
  const [made, setMade] = useState<NewAccessKey | null>(null)
  const [copied, setCopied] = useState(false)
  // It can never be shown again, so it must not get lost by a click beside the window.
  const mayLeave = () => !made || copied || confirm('Continue without copying the key? It cannot be shown again.')
  const show = (x: NewAccessKey | null) => { setMade(x); setCopied(false) }
  return (
    <Dialog title={made ? `Access key for “${made.name}”` : `Access keys of “${space.name}”`} open={open} onClose={() => { show(null); onClose() }} mayClose={mayLeave} className="keys-dialog">
      {made
        ? <NewKey made={made} copied={copied} onCopied={() => setCopied(true)} onDone={() => { if (mayLeave()) show(null) }} />
        : <Keys space={space} onMade={show} />}
    </Dialog>
  )
}

function Keys({ space, onMade }: { space: Workspace; onMade: (x: NewAccessKey) => void }) {
  const client = useQueryClient()
  const may = useMay('keys')
  const [name, setName] = useState('')
  const [days, setDays] = useState(90)
  const keys = useQuery({ queryKey: ['access-keys', space.id], queryFn: () => api.accessKeys(space.id), staleTime: 0 })
  const onSettled = () => client.invalidateQueries({ queryKey: ['access-keys', space.id] })
  const make = useMutation({ mutationFn: () => api.makeAccessKey(space.id, name, days), onSuccess: onMade, onSettled, gcTime: 0 })
  const remove = useMutation({ mutationFn: (x: AccessKey) => api.removeAccessKey(space.id, x.id), onSettled })
  const error = keys.error ?? make.error ?? remove.error
  const submit = (e: FormEvent) => { e.preventDefault(); if (name.trim()) make.mutate() }
  const ask = (x: AccessKey) => { if (!x.works || confirm(`Delete the access key “${x.name}”? Programs that use it immediately lose access.`)) remove.mutate(x) }

  return (
    <div className="space-settings">
      <p className="muted small">An access key allows a test bench to upload to this workspace automatically. It grants no other permissions. Recordings show the name of the person who created the key.</p>
      {may ? (
        <form onSubmit={submit}>
          <input aria-label="Name of the key" placeholder="Where it is used, such as Brake bench 3" maxLength={80} value={name} onChange={(e) => { setName(e.target.value); make.reset() }} />
          <select aria-label="How long the key works" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {Object.entries(LASTS).map(([n, text]) => <option key={n} value={n}>{text}</option>)}
          </select>
          <button type="submit" className="primary" disabled={!name.trim() || make.isPending}>Create key</button>
        </form>
      ) : <TeamsOnly about="keys">Access keys require a team.</TeamsOnly>}
      {error && <Notice tone="error">{error.message}</Notice>}
      {!keys.data && !keys.error && <Spinner label="Loading" />}
      {keys.data?.length === 0 && <p className="empty">There are no keys yet.</p>}
      {!!keys.data?.length && (
        <ul className="access-keys">
          {keys.data.map((x) => {
            const { text, tone } = stateOf(x)
            return (
              <li key={x.id}>
                <span className="name">
                  <b>{x.name}</b> <span className="muted small">…{x.ending}</span>
                  <span className="muted small block"><span className={TONES[tone]}>{text}</span> · {x.used_at ? `Last used: ${ago(x.used_at)}` : 'Never used'}{!x.mine && ` · Created by ${x.by}`}</span>
                </span>
                <IconButton icon="trash" label={`Delete the key ${x.name}`} disabled={remove.isPending} onClick={() => ask(x)} />
              </li>
            )
          })}
        </ul>
      )}
      <details className="key-help">
        <summary>How to set up a test bench</summary>
        <SetUp />
      </details>
    </div>
  )
}

/** Only this, because it is the only time that the key is there. */
function NewKey({ made, copied, onCopied, onDone }: { made: NewAccessKey; copied: boolean; onCopied: () => void; onDone: () => void }) {
  return (
    <div className="space-settings">
      <section className="new-key" aria-label="The new key">
        <b>Copy the key now. It is never shown again.</b>
        <div>
          <input readOnly aria-label="The key" value={made.key} onFocus={(e) => e.target.select()} onCopy={onCopied} />
          <button type="button" className={copied ? '' : 'primary'} onClick={() => void copyText(made.key).then((ok) => { if (ok) onCopied() })}><Icon name={copied ? 'check' : 'copy'} /> {copied ? 'Key copied' : 'Copy key'}</button>
        </div>
        <span className="muted small">Anyone with this key can upload in your name. Treat it like a password. It is valid until {date(made.expires_at)}.</span>
      </section>
      <SetUp />
      <footer className="key-done"><button type="button" className={copied ? 'primary' : ''} onClick={onDone}>Done</button></footer>
    </div>
  )
}

/** Three steps on the other PC */
function SetUp() {
  const [system, setSystem] = useState<System>(() => systemOf(navigator.userAgent))
  const commands = commandsFor(system, location.origin)
  return (
    <section className="key-setup" aria-label="Set up the test bench">
      <header>
        <h3>On the test bench</h3>
        <div className="segmented" role="group" aria-label="System of the test bench">
          {(Object.keys(SYSTEMS) as System[]).map((x) => <button key={x} type="button" aria-pressed={x === system} onClick={() => setSystem(x)}>{SYSTEMS[x]}</button>)}
        </div>
      </header>
      <ol>
        <Step title="Download the program" hint="It requires only Python 3.9 or newer.">
          <a className="button" href={`/${PROGRAM}`} download><Icon name="download" /> Download {PROGRAM}</a>
        </Step>
        <Step title="Enter the key" hint={`${system === 'windows' ? 'In PowerShell. ' : ''}Put your key between the quotation marks.`}><Command text={commands.key} what="the line for the key" /></Step>
        <Step title="Upload" hint={<>Name one or more files. Add <code>--wait</code> to wait until they are ready.</>}><Command text={commands.upload} what="the line for the upload" /></Step>
      </ol>
    </section>
  )
}

const Step = ({ title, hint, children }: { title: string; hint: ReactNode; children: ReactNode }) => (
  <li><div><b>{title}</b><span className="muted small">{hint}</span>{children}</div></li>
)

function Command({ text, what }: { text: string; what: string }) {
  const [copied, setCopied] = useState('')
  const done = copied === text
  return (
    <div className="key-command">
      <code>{text}</code>
      <IconButton icon={done ? 'check' : 'copy'} label={done ? 'Copied' : `Copy ${what}`} onClick={() => void copyText(text).then((ok) => { if (ok) setCopied(text) })} />
    </div>
  )
}
