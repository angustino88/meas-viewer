import { useMutation } from '@tanstack/react-query'
import { api } from '../../api/client'
import type { Team, TeamService } from '../../api/types'
import { formatMoney } from '../../shared/money'
import { Notice } from '../../shared/ui'
import { AnswerRow } from './Asking'
import { useRefreshTeams } from './state'
import { date } from './teams'

/** A service of the development team, which is only billed after a manager has approved it. Administrators can withdraw it. */
export function ServiceRow({ x, team, decides }: { x: TeamService; team: Team; decides: boolean }) {
  const act = useMutation({ mutationFn: (f: () => Promise<void>) => f(), onSettled: useRefreshTeams() })
  const text = (
    <>
      <span>{x.text}{x.feedback !== null && <> (<a href={`#/feedback/${x.feedback}`}>feedback #{x.feedback}</a>)</>}: <b>{formatMoney(x.amount, team.currency)}</b>, charged once</span>
      {act.error && <Notice tone="error">{act.error.message}</Notice>}
    </>
  )
  if (decides) return <AnswerRow name="Development team" about={`Service, ${date(x.created_at)}`} yes="Approve" busy={act.isPending} answer={(approve, why = '') => act.mutate(() => api.answerService(team.id, x.id, approve, why))}>{text}</AnswerRow>
  return (
    <li>
      <div><b>Service</b><span className="muted small">{date(x.created_at)}, awaiting approval by a manager</span><span className="spacer" /><button type="button" disabled={act.isPending} onClick={() => act.mutate(() => api.withdrawService(team.id, x.id))}>Withdraw</button></div>
      {text}
    </li>
  )
}
