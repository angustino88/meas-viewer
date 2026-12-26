import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import { Icon } from '../../shared/ui'

/** Whether this server can send e-mails. The settings are only on the server, see README.md. With a problem it is above the report, else `late` below it. */
export function MailState({ late }: { late: boolean }) {
  const client = useQueryClient()
  const { data } = useQuery({ queryKey: ['mail-report'], queryFn: api.mailReport, refetchInterval: 60_000 })
  const test = useMutation({ mutationFn: api.testMail, onSettled: () => client.invalidateQueries({ queryKey: ['mail-report'] }) })
  if (!data) return null
  const { sender, problems } = data
  if (late === problems > 0) return null
  return (
    <section className="card mail-state" aria-label="E-mails">
      <Icon name={sender && !problems && !test.error ? 'mail' : 'warning'} size={18} />
      <span>
        {!sender ? <><b>This server sends no e-mails.</b> People only see what is new behind the bell. README.md says how to set it up.</>
          : <><b>E-mails come from {sender}.</b>{problems > 0 && ` ${problems} ${problems === 1 ? 'has' : 'have'} not arrived in the last 7 days. Send a test to see why.`}</>}
        {test.isSuccess && <span className="good" role="status"> The mail server took the test. Look into your mailbox.</span>}
        {test.error && <span className="error-text" role="alert"> {test.error.message}</span>}
      </span>
      <span className="spacer" />
      {sender && <button type="button" disabled={test.isPending} onClick={() => test.mutate()}>{test.isPending ? 'Sending' : 'Send me a test'}</button>}
    </section>
  )
}
