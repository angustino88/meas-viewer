import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import type { DatabaseMessageHead, Importance, LostSignal, MessageDifference, PairsByHand, ReviewMark } from '../../api/types'
import { download } from '../../shared/download'
import { formatCount } from '../../shared/format'
import { Popup } from '../../shared/Popup'
import { Icon, IconButton, Notice, Spinner } from '../../shared/ui'
import { csvText } from '../analysis/busTable'
import { RowList } from '../analysis/RowList'
import type { BusChoice } from '../trace/databases'
import { BitLayouts } from './BitLayout'
import { Comments } from './Comments'
import { countLevels, differencesTable, EFFECT, keyOf, LEVEL, LEVELS, linesOf, listRows, messagesIn, type ListRow, messageId, nameOf, partnerNames, type Repeated, repeatedText, type ReviewText, STATUS, summary, withLevels } from './compare'
import { FitDialog } from './FitDialog'
import { Avatar } from '../live/Person'
import { personColors } from '../live/people'
import { useLive, usePointers } from '../live/state'
import { Alike, Dot, Level, Mark, Probably } from './marks'
import { countPairs, isAlone, join, newlyAlone, NO_PAIRS, separate, type Step } from './matching'
import { Details, search, SearchField, Unread } from './Messages'
import { currentNode, messagesOf, type NodeFilter, nodeText, ofNode } from './nodes'
import { comparisonQuery, messageQuery, similarQuery } from './queries'
import type { Recording } from './RecordingChoice'
import { Report } from './Report'
import { dateOf, messageKey, perPerson, reviewKey } from './review'
import { SideBySide } from './SideBySide'
import { type Tab, usePlace, useShown } from './together'
import { Similar } from './Similar'
import { Tabs } from './Tabs'
import { lostQuery, placesText, UsageDialog } from './UsageDialog'
import { useReview } from './useReview'
import { Values } from './Values'

const main = (d: MessageDifference) => (d.after ?? d.before)!
const base = (name: string) => name.replace(/\.\w+$/, '')

interface Props { first: BusChoice; second: BusChoice; names: [string, string]; space: string; editable: boolean; node: NodeFilter | null; pairs: PairsByHand; setPairs: (to: PairsByHand) => void }
const NONE: MessageDifference[] = []
const ROLE_TEXT = { any: 'sends or receives', sends: 'sends', receives: 'receives' }
const NOTHING = { any: 'It has no messages in these files.', sends: 'It sends no messages in these files.', receives: 'It receives no messages in these files.' }

/** What is different between two files. The first one counts as the old one. */
export function Differences({ first, second, names, space, editable, node: asked, pairs, setPairs }: Props) {
  const found = useQuery(comparisonQuery(first, second, pairs))
  const node = currentNode(found.data?.nodes ?? [], asked)
  const lost = useQuery(lostQuery(first, second, pairs))
  const { text, status, levels: onlyLevels, combined, open, talked, chosen, member, tab } = useShown()
  const levels = useMemo(() => new Set<Importance>(onlyLevels), [onlyLevels])
  const set = useShown.setState
  const setChosen = (chosen: string | null) => set({ chosen })
  const setMember = (member: string | null) => set({ member })
  const setTab = (tab: Tab) => set({ tab })
  const [last, setLast] = useState<Step | null>(null)
  const view = useRef<HTMLDivElement>(null)
  const drafts = useRef(new Map<string, string>()) // comments that are not sent yet
  const toList = useRef(false) // the button that had the focus is gone, so the list gets it
  const [recording, setRecording] = useState<Recording>({ id: '', channel: null })
  const [dialog, setDialog] = useState<'usage' | 'fit' | 'export' | null>(null)
  const [printing, setPrinting] = useState(false)
  const review = useReview(first, second, node, pairs)
  const { people, client, leader } = useLive()
  const { bus } = first
  const everything = found.data?.differences ?? NONE
  // There can be thousands of messages, so this is not done again for each click.
  const differences = useMemo(() => ofNode(everything, node), [everything, node?.name, node?.role])
  const counts = useMemo(() => countLevels(differences), [differences])
  const full = useMemo(() => new Map(everything.map((d) => [keyOf(d), d])), [everything])
  const wanted = useMemo(() => search(text), [text])
  const inLevels = useMemo(() => {
    const matching = differences.filter((d) => [d.before, d.after].some((m) => m && wanted.test({ name: m.name, context: messageId(bus, m) })) || d.signals.some((s) => [s.before, s.after].some((name) => name && wanted.test({ name }))))
    return levels.size ? withLevels(matching, levels) : matching
  }, [differences, wanted, levels, bus])
  const listed = useMemo(() => inLevels.filter((d) => !status || d.status === status), [inLevels, status])
  const all = useMemo(() => listRows(listed, combined), [listed, combined])
  const settled = !found.isPlaceholderData
  const pointers = usePointers((s) => s.shown)
  const colors = useMemo(() => personColors(people.map((p) => p.name)), [people])
  /** Others in the session: the one with control, and who looks at something else. The rest is where the one with control is. */
  const peopleAt = (r: ListRow) => (!pointers ? [] : people.filter((p) => p.client !== client && (p.client === leader || !p.following) && p.pointer?.row === reviewKey(r)).map(({ name }) => ({ name, color: colors.get(name) })))
  useEffect(() => {
    if (!toList.current || !settled) return
    toList.current = false
    const timer = setTimeout(() => view.current?.querySelector<HTMLElement>('.row.active')?.focus(), 60) // after it was scrolled to
    return () => clearTimeout(timer)
  }, [found.data, settled, member])
  if (found.error) return <Notice tone="error">{found.error.message}{countPairs(pairs) > 0 && <> <button type="button" className="link" onClick={() => setPairs(NO_PAIRS)}>Compare without them</button></>}</Notice>
  if (!found.data) return <Spinner label="Comparing the files" />

  const same = node ? messagesOf(found.data.nodes, node) - differences.length : found.data.same
  const byHand = countPairs(pairs)
  // Another step, or the back button, can have changed the pairs since then.
  const step = last && last.to.joined === pairs.joined && last.to.apart === pairs.apart ? last : null
  const undoStep = () => { if (!step) return; setChosen(step.chosen); setMember(null); toList.current = true; setPairs(step.from) }
  const notes = (
    <>
      <Unread count={found.data.unread_before} file={names[0]} /><Unread count={found.data.unread_after} file={names[1]} />
      {step && <LastStep step={step} lost={found.isPlaceholderData ? NONE : newlyAlone(everything, step)} undo={undoStep} />}
      {(step ? byHand > 1 : byHand > 0) && <p className="by-hand">{byHand === 1 ? 'One pair of messages was' : `${formatCount(byHand)} pairs of messages were`} joined or separated by hand. The link of this page has {byHand === 1 ? 'it' : 'them'} too. <button type="button" className="link" onClick={() => setPairs(NO_PAIRS)}>Undo {byHand === 1 ? 'it' : 'all'}</button></p>}
    </>
  )
  if (!differences.length) return <>{notes}<div className="all-same"><Icon name="check" size={28} /><strong>No differences{node && ` for ${nodeText(found.data.nodes, node.name)}`}</strong><span>{node && !same ? NOTHING[node.role] : `Both files are identical for all ${formatCount(same)} message${same === 1 ? '' : 's'}${node ? ` that it ${ROLE_TEXT[node.role]}` : ''}.`}</span></div></>

  const markOf = (r: ListRow) => review.markOf(reviewKey(r))
  const ownRow = new Set(all.map((r) => r.key))
  /** Messages that are only in this repeated change, and have comments of their own. */
  const inGroup = (r: ListRow) => (r.group && review.commented ? messagesIn(r.group).filter((m) => !ownRow.has(keyOf(m)) && review.commentsOf(messageKey(m)).length) : [])
  const countComments = (r: ListRow) => review.commentsOf(reviewKey(r)).length + inGroup(r).reduce((n, m) => n + review.commentsOf(messageKey(m)).length, 0)
  const onlyTalked = talked && review.commented // the last comment can be deleted
  const rows = all.filter((r) => !(open && markOf(r)) && (!onlyTalked || countComments(r)))
  const at = Math.max(rows.findIndex((r) => r.key === chosen), 0)
  const shown = rows[at]
  const inside = member && shown?.group?.members.some((x) => keyOf(x.message) === member) ? full.get(member) : undefined
  const marks = all.flatMap((r) => markOf(r) ?? []), done = marks.length
  const repeats = combined ? all.flatMap((r) => r.group ?? []) : []

  const toggle = (level: Importance) => set({ levels: LEVELS.filter((x) => levels.has(x) !== (x === level)) })
  const go = (to: number) => { const row = rows[to]; if (row) { setChosen(row.key); setMember(null) } }
  /** When only the rest is listed, the next one takes the place of a reviewed one. */
  const tick = (row: ListRow, on: boolean) => { if (open && on) setChosen((rows[at + 1] ?? rows[at - 1])?.key ?? null); review.mark(reviewKey(row), on) }
  /** The number of a message of the old file, and of one of the new file. */
  const change = (to: PairsByHand, joined: boolean, before: DatabaseMessageHead, after: DatabaseMessageHead) => {
    const key = keyOf({ before: null, after })
    setLast({ from: pairs, to, joined, before, after, alone: new Set(everything.filter(isAlone).map(keyOf)), chosen: shown?.key ?? null })
    setChosen(key); setMember(null); toList.current = true; setPairs(to)
  }
  const joinIt = (before: DatabaseMessageHead, after: DatabaseMessageHead) => { setTab('changes'); change(join(pairs, [before.number, after.number]), true, before, after) }
  const takeApart = (before: DatabaseMessageHead, after: DatabaseMessageHead) => change(separate(pairs, [before.number, after.number]), false, before, after)
  const similar = { first, second, names, pairs, join: joinIt, separate: takeApart }
  const usedIn = (message: string | undefined, signal: string | null) => lost.data?.find((x) => x.message === message && x.signal === signal)?.places
  const reviewOf: ReviewText = (r) => {
    const mark = markOf(r)
    return { by: mark ? `${mark.by}, ${dateOf(mark.at)}` : null, comments: review.commentsOf(reviewKey(r)).map((x) => `${x.by}, ${dateOf(x.at)}: ${x.text}`).join('\n') || null }
  }
  /** On paper, the messages of a repeated change have no place of their own. */
  const reviewInReport: ReviewText = (r) => {
    const { by, comments } = reviewOf(r)
    const more = inGroup(r).flatMap((m) => review.commentsOf(messageKey(m)).map((x) => `${(m.after ?? m.before)!.name}: ${x.by}, ${dateOf(x.at)}: ${x.text}`))
    return { by, comments: [...(comments ? [comments] : []), ...more].join('\n') || null }
  }
  const save = () => { setDialog(null); download(new Blob([csvText(differencesTable(listed, bus, repeats, reviewOf))], { type: 'text/csv' }), `${base(names[0])}_and_${base(names[1])}${node ? `_${node.name}` : ''}.csv`) }

  const seen = shown && markOf(shown)
  const controls = shown && (
    <>
      <label className="inline" title={editable ? 'Visible with your name to everyone with access to this workspace' : 'You can only view this workspace'}><input type="checkbox" checked={!!seen} disabled={!editable || !review.ready} onChange={(e) => tick(shown, e.target.checked)} /> Reviewed</label>
      {seen && <span className="muted" title={dateOf(seen.at)}>by {seen.by}</span>}
      <IconButton icon="up" label="The one above" disabled={at === 0} onClick={() => go(at - 1)} />
      <IconButton icon="down" label="The one below" disabled={at >= rows.length - 1} onClick={() => go(at + 1)} />
    </>
  )
  const comments = (of: string) => <Comments key={of} of={of} review={review} editable={editable} drafts={drafts.current} />
  return (
    <>
      {notes}
      {shown && <Here row={reviewKey(shown)} />}
      {review.error && <Notice tone="error">{review.error.message}</Notice>}
      <div className="database-summary">
        <div role="group" aria-label="How important">
          {LEVELS.map((level) => (
            <button key={level} type="button" aria-pressed={levels.has(level)} disabled={!counts[level]} title={`${LEVEL[level].hint}.\nClick to list only these`} onClick={() => toggle(level)}>
              <b>{formatCount(counts[level])}</b><span><Dot level={level} />{LEVEL[level].name}</span><small>{EFFECT[level]}</small>
            </button>
          ))}
        </div>
        <div className="fact"><b>{formatCount(same)}</b><span>The same</span><small>In both files</small></div>
        <Usage lost={lost.data} show={() => setDialog('usage')} />
      </div>
      <div className="database-tools">
        <SearchField text={text} set={(text) => set({ text })} />
        <div className="segmented" role="group" aria-label="Which differences">
          <button type="button" aria-pressed={!status} onClick={() => set({ status: null })}>All {formatCount(inLevels.length)}</button>
          {(['changed', 'added', 'removed'] as const).map((s) => <button key={s} type="button" aria-pressed={status === s} onClick={() => set({ status: s })}>{STATUS[s]} {formatCount(inLevels.filter((d) => d.status === s).length)}</button>)}
        </div>
        <label className="inline" title="The same change in many messages is one row"><input type="checkbox" checked={combined} onChange={(e) => set({ combined: e.target.checked })} /> Combine repeated changes</label>
        <label className="inline"><input type="checkbox" checked={open} onChange={(e) => set({ open: e.target.checked })} /> Hide reviewed</label>
        <span className="spacer" />
        <button type="button" title="Which of the two files describes a recording better" onClick={() => setDialog('fit')}><Icon name="checks" /> Check with a recording</button>
        <Popup open={dialog === 'export'} onClose={() => setDialog(null)} width={270}
          button={<button type="button" disabled={!listed.length} aria-expanded={dialog === 'export'} onClick={() => setDialog(dialog === 'export' ? null : 'export')}><Icon name="download" /> Export</button>}>
          <div className="export-menu">
            <button type="button" onClick={save}><span>Save as CSV<small>With all details, for Excel</small></span></button>
            <button type="button" onClick={() => { setDialog(null); setPrinting(true) }}><span>Print a report<small>On paper, or as a PDF for others</small></span></button>
          </div>
        </Popup>
      </div>
      <div className="database-view" ref={view}>
        <div className="database-list">
          {rows.length ? (
            <RowList label="Differences" count={rows.length} selected={at} pick={go}
              columns={[{ title: 'ID', width: '112px' }, { title: 'Message', width: '1fr' }, { title: 'Difference', width: '1fr' }, { title: '', width: people.length > 1 ? '92px' : '46px', right: true }]}
              cells={(i) => { const r = rows[i]!; return [...(r.group ? groupCells(r.group) : cells(r.d, bus)).map((x, k) => (markOf(r) ? <span key={k} className="reviewed">{x}</span> : x)), <Signs key="signs" mark={markOf(r)} comments={countComments(r)} people={peopleAt(r)} />] }} />
          ) : <p className="empty">{all.length ? open && done === all.length ? 'All differences are reviewed.' : 'No remaining difference has a comment.' : 'No difference matches.'}</p>}
          <footer>
            <div className="progress" role="img" aria-label={`${done} of ${all.length} reviewed`}><i style={{ width: `${all.length ? (100 * done) / all.length : 0}%` }} /></div>
            <span className="muted" role="status" title={perPerson(marks)}>{formatCount(done)} of {formatCount(all.length)} reviewed</span>
            {review.commented && <label className="inline" title="List only what has comments"><input type="checkbox" checked={talked} onChange={(e) => set({ talked: e.target.checked })} /> With comments</label>}
          </footer>
        </div>
        {shown?.group ? (inside ? (
            <Changes key={member} d={inside} full={inside} first={first} second={second} names={names} usedIn={usedIn} space={space} tab={tab} setTab={setTab} similar={similar} recording={recording} setRecording={setRecording} repeated={false} below={comments(messageKey(inside))}
              controls={<button type="button" autoFocus onClick={() => { toList.current = true; setMember(null) }}><Icon name="back" /> The {formatCount(shown.group.messages)} messages</button>} />
          ) : <Members commentsOf={(d) => review.commentsOf(messageKey(d)).length} below={comments(reviewKey(shown))} of={shown.group} bus={bus} names={names} controls={controls} open={(d) => setMember(keyOf(d))} />)
          : shown?.d && (shown.d.status === 'changed' ? (
            <Changes key={shown.key} d={shown.d} full={full.get(shown.key)!} first={first} second={second} names={names} usedIn={usedIn} space={space} controls={controls} tab={tab} setTab={setTab} similar={similar} recording={recording} setRecording={setRecording} below={comments(reviewKey(shown))}
              repeated={repeats.some((x) => x.members.some((m) => keyOf(m.message) === shown.key))} />
          ) : (
            <Alone key={`${shown.key}/${shown.d.status}`} below={comments(reviewKey(shown))} d={shown.d} similar={similar} head={controls} open={tab === 'similar'} setOpen={(on) => setTab(on ? 'similar' : 'changes')}
              note={<p><Mark status={shown.d.status} /> Only in <b>{names[shown.d.after ? 1 : 0]}</b>. {shown.d.notes.join(' ')}</p>} />
          ))}
      </div>
      <UsageDialog open={dialog === 'usage'} onClose={() => setDialog(null)} first={first} second={second} pairs={pairs} names={names} editable={editable} />
      <FitDialog open={dialog === 'fit'} onClose={() => setDialog(null)} first={first} second={second} names={names} space={space} recording={recording} setRecording={setRecording} />
      {printing && <Report rows={all} bus={bus} names={names} files={[first.label, second.label]} same={same} counts={counts} reviewOf={reviewInReport} done={() => setPrinting(false)}
        limits={[...(node ? [`what ${nodeText(found.data.nodes, node.name)} ${ROLE_TEXT[node.role]}`] : []), ...LEVELS.filter((x) => levels.has(x)).map((x) => LEVEL[x].name), ...(status ? [STATUS[status]] : []), ...(wanted.empty ? [] : [`“${text.trim()}”`])]} />}
    </>
  )
}

/** Tells the others in the session on which row this person is. */
function Here({ row }: { row: string }) {
  useEffect(() => { usePlace.setState({ row }); return () => usePlace.setState({ row: null }) }, [row])
  return null
}

/** What came of the last step. It can take the partner of another message away. */
function LastStep({ step: { joined, before, after }, lost, undo }: { step: Step; lost: MessageDifference[]; undo: () => void }) {
  return (
    <p className={`by-hand step ${lost.length ? 'affects' : ''}`} role="status">
      {lost.length > 0 && <Icon name="warning" size={14} />}
      {joined ? <><b>{before.name}</b> is compared with <b>{after.name}</b> now.</> : <>The old <b>{before.name}</b> and the new <b>{after.name}</b> are two messages now.</>}
      {lost.map((d) => <span key={keyOf(d)}> The {d.after ? 'new' : 'old'} <b>{main(d).name}</b> has lost its partner by this, and is <Mark status={d.status} />.</span>)}
      {' '}<button type="button" className="link" onClick={undo}>Undo this step</button>
    </p>
  )
}

/** Does the workspace need the names of the old file? */
function Usage({ lost, show }: { lost: LostSignal[] | undefined; show: () => void }) {
  if (!lost?.length) return <div className="fact"><b>{lost ? 0 : '…'}</b><span>Used in this workspace</span><small>{lost ? 'No display or check loses a signal' : 'Checking displays and checks'}</small></div>
  return (
    <button type="button" className="affected" onClick={show} title="Show which displays and checks these are">
      <b>{formatCount(lost.length)}</b><span><Icon name="warning" size={14} /> Used in this workspace</span><small>Renamed or removed signals. <u>Show where</u></small>
    </button>
  )
}

const CommentCount = ({ n }: { n: number }) => (n > 0 ? <span className="comment-count" title={`${n} comment${n === 1 ? '' : 's'}`}><Icon name="comment" size={14} />{n}<span className="sr-only"> comments</span></span> : null)

function Signs({ mark, comments, people }: { mark: ReviewMark | undefined; comments: number; people: { name: string; color: string | undefined }[] }) {
  return (
    <span className="signs">
      {people.map(({ name, color }) => <span key={name} title={`${name} is here`}><Avatar name={name} color={color} /><span className="sr-only">{name} is here</span></span>)}
      <CommentCount n={comments} />
      {mark && <span className="good" title={`Reviewed by ${mark.by}, ${dateOf(mark.at)}`}><Icon name="check" size={14} /><span className="sr-only">Reviewed</span></span>}
    </span>
  )
}

function cells(d: MessageDifference, bus: number): ReactNode[] {
  const m = main(d)
  return [
    <><Level level={d.level} />{messageId(bus, m)}</>,
    <span title={m.name}>{m.name}</span>,
    d.status === 'changed' ? <span title={summary(d)}>{!d.sure && <><Probably /> </>}{summary(d)}</span> : <Mark status={d.status} />,
  ]
}

const groupCells = (x: Repeated): ReactNode[] => [
  <><Level level={x.level} /><span className="muted">Repeated</span></>,
  `${formatCount(x.messages)} messages`,
  <span title={repeatedText(x)}>{repeatedText(x)}</span>,
]

interface ChangesProps extends Omit<Props, 'editable' | 'node' | 'pairs' | 'setPairs'> {
  d: MessageDifference // what the list has of it
  full: MessageDifference
  repeated: boolean
  below: ReactNode
  controls: ReactNode
  tab: Tab
  setTab: (to: Tab) => void
  similar: Choosing
  recording: Recording
  setRecording: (to: Recording) => void
  usedIn: (message: string | undefined, signal: string | null) => { kind: string; name: string }[] | undefined
}

function Changes({ d: listed, full, repeated, below, first, second, names, space, controls, tab, setTab, similar, recording, setRecording, usedIn }: ChangesProps) {
  const [every, setEvery] = useState(false)
  const d = every ? full : listed
  const lines = linesOf(d, first.bus)
  const left = linesOf(full, first.bus).length - lines.length
  const m = main(full)
  const tabs: { id: Tab; name: string }[] = [{ id: 'changes', name: 'Changes' }, { id: 'bits', name: 'Bit layout' }, { id: 'all', name: 'All signals' }, ...(m.containers.length ? [] : [{ id: 'values' as const, name: 'Values' }]), { id: 'similar', name: 'Similar messages' }]
  const at = tabs.some((t) => t.id === tab) ? tab : 'changes'
  return (
    <section className="database-details">
      <div className="detail-head"><h3>{m.name}</h3><span className="muted">{messageId(first.bus, m)}</span><Alike of={full} /><span className="spacer" />{controls}</div>
      {m.containers.length > 0 && <dl><div><dt>{nameOf('containers', false)}</dt><dd>{m.containers.join(', ')}</dd></div></dl>}
      <Tabs label="Details" tabs={tabs} chosen={at} choose={setTab} />
      {at === 'changes' ? (
        <>
          <Lines lines={lines} d={full} names={names} usedIn={usedIn} />
          {(left > 0 || every) && <p className="muted">{every ? 'All changes of this message are listed. ' : `${formatCount(left)} more change${left === 1 ? '' : 's'}${repeated ? ' of this message, which many others have too' : ' of this message'}. `}<button type="button" className="link" onClick={() => setEvery(!every)}>{every ? 'Show less' : 'Show all'}</button></p>}
        </>
      ) : at === 'values' ? <Values first={first} second={second} numbers={{ before: full.before!.number, after: full.after!.number }} names={names} space={space} recording={recording} setRecording={setRecording} />
        : at === 'similar' ? <SimilarTo d={full} {...similar} />
        : <Both d={full} first={first} second={second} names={names} view={at} />}
      {below}
    </section>
  )
}

/** What is needed to choose another message. */
type Choosing = Pick<Props, 'first' | 'second' | 'names' | 'pairs'> & Record<'join' | 'separate', (before: DatabaseMessageHead, after: DatabaseMessageHead) => void>

function SimilarTo({ d, join, separate, ...rest }: { d: MessageDifference } & Choosing) {
  const { after, before } = d
  return after
    ? <Similar {...rest} side="after" message={after} join={(x) => join(x, after)} separate={(x) => separate(x, after)} />
    : <Similar {...rest} side="before" message={before!} join={(x) => join(before!, x)} separate={(x) => separate(before!, x)} />
}

/** A message that only one of the files has. How many others are like it stands on the tab, because it can be one of them. */
function Alone({ d, similar, head, note, below, open, setOpen }: { d: MessageDifference; similar: Choosing; head: ReactNode; note: ReactNode; below: ReactNode; open: boolean; setOpen: (open: boolean) => void }) {
  const { first, second, pairs } = similar
  const found = useQuery(similarQuery(first, second, pairs, d.after ? 'after' : 'before', main(d).number))
  return <Details of={d.after ? second : first} number={main(d).number} head={head} note={note} below={below}
    more={{ name: `Similar messages${found.data ? ` (${found.data.length})` : ''}`, open, show: setOpen, content: <SimilarTo d={d} {...similar} /> }} />
}

function Lines({ lines, d, names, usedIn }: { lines: ReturnType<typeof linesOf>; d: MessageDifference; names: string[]; usedIn: ChangesProps['usedIn'] }) {
  const before = new Map(d.signals.map((s) => [s.after ?? s.before, s.before]))
  /** Once for each signal, at its first line. */
  const places = lines.map((x, i) => (x.signal === lines[i - 1]?.signal ? undefined : usedIn(d.before?.name, before.get(x.signal) ?? null)))
  const withNotes = lines.some((x, i) => x.note || places[i])
  return (
    <div className="table-scroll">
      <table className="data-table changes">
        <thead><tr><th>Signal</th><th>What</th><th title={names[0]}>{names[0]}</th><th title={names[1]}>{names[1]}</th>{withNotes && <th>What it means</th>}</tr></thead>
        <tbody>
          {lines.map((x, i) => (
            <tr key={i} className={x.signal === lines[i + 1]?.signal ? 'more' : ''}>
              <td>{x.signal === lines[i - 1]?.signal && i ? '' : x.signal ?? <span className="muted">Message</span>}</td>
              <td className="what"><Level level={x.level} />{x.status === 'changed' ? x.what : <Mark status={x.status} />}</td>
              <td className="old">{x.before}</td><td className="new">{x.after}</td>
              {withNotes && <td>{x.what === 'Name' && x.signal && !x.sure && <><Probably /> </>}{x.note} {places[i] && <span className="used">Used in {placesText(places[i]!)}.</span>}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** What needs everything that both files say about the message. */
function Both({ d, first, second, names, view }: { d: MessageDifference; first: BusChoice; second: BusChoice; names: [string, string]; view: 'bits' | 'all' }) {
  const before = useQuery(messageQuery(first, d.before!.number)), after = useQuery(messageQuery(second, d.after!.number))
  const error = before.error ?? after.error
  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!before.data || !after.data) return <Spinner label="Loading" />
  if (view === 'all') return <SideBySide d={d} before={before.data} after={after.data} names={names} />
  const old = partnerNames(d)
  const levelsOf = (side: 'before' | 'after') => new Map(d.signals.flatMap((s) => (s[side] === null ? [] : [[s[side], s.level] as const])))
  return <BitLayouts sides={[
    { title: names[0], message: before.data, levels: levelsOf('before') },
    { title: names[1], message: after.data, levels: levelsOf('after'), partner: (name) => old.get(name) ?? name },
  ]} />
}

/** Everything that has the same change. */
function Members({ of, bus, names, controls, below, commentsOf, open }: { of: Repeated; bus: number; names: string[]; controls: ReactNode; below: ReactNode; commentsOf: (d: MessageDifference) => number; open: (d: MessageDifference) => void }) {
  return (
    <section className="database-details">
      <div className="detail-head"><h3>{repeatedText(of)}</h3><span className="spacer" />{controls}</div>
      <p className="muted">The same change in {formatCount(of.messages)} messages{of.ofSignals && of.members.length > of.messages ? `, at ${formatCount(of.members.length)} signals` : ''}, from {names[0]} to {names[1]}. {of.note}</p>
      <div className="table-scroll">
        <table className="data-table changes">
          <thead><tr><th>ID</th><th>Message</th>{of.ofSignals && <th>Signal</th>}</tr></thead>
          <tbody>{of.members.map(({ message, signal }, i) => <tr key={i}><td>{messageId(bus, main(message))}</td><td><button type="button" className="link" title="Show all differences in this message" onClick={() => open(message)}>{main(message).name}</button><CommentCount n={commentsOf(message)} /></td>{of.ofSignals && <td>{signal}</td>}</tr>)}</tbody>
        </table>
      </div>
      {below}
    </section>
  )
}
