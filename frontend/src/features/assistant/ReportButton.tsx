import { useQuery } from '@tanstack/react-query'
import { useMemo, useRef, useState } from 'react'
import type { Analysis, Group } from '../../api/types'
import { download } from '../../shared/download'
import { Dialog, Icon, Notice, Spinner } from '../../shared/ui'
import { curvesOf } from './curves'
import { type About, reportName, reportPage } from './report'

/** A link such as #E4 would load the tool itself into the frame, because the page in it has the address of the tool. */
function followLinks(page: Document) {
  page.addEventListener('click', (e) => {
    const target = (e.target as Element).closest('a')?.getAttribute('href')
    if (!target?.startsWith('#')) return
    e.preventDefault()
    page.getElementById(target.slice(1))?.scrollIntoView({ behavior: 'smooth' })
  })
}

/** Opens the report of an answer, to read, print or save it. `gone`: the recording was deleted, so there are no curves. */
export function ReportButton({ x, about, groups, gone = false }: { x: Analysis; about: About; groups: Group[]; gone?: boolean }) {
  const [open, setOpen] = useState(false)
  const frame = useRef<HTMLIFrameElement>(null)
  const { data: curves, error } = useQuery({
    queryKey: ['report', x.id, x.steps.length], queryFn: ({ signal }) => curvesOf(about.id, x, groups, about.duration_ns, signal),
    enabled: open && !gone, staleTime: 0, gcTime: 0, retry: false,
  })
  const ready = gone || !!curves || !!error
  const page = useMemo(() => (open && ready ? reportPage(x, about, groups, curves, gone ? '' : new URL(`#/m/${about.id}`, location.href).href) : ''), [open, ready, x, about, groups, curves, gone])
  return (
    <>
      <button type="button" title="The answer with its curves and all results, for a ticket, an e-mail or paper" onClick={() => setOpen(true)}><Icon name="guide" /> Report</button>
      <Dialog title="Report" open={open} onClose={() => setOpen(false)} className="report-dialog" actions={(
        <span className="report-actions">
          <button type="button" disabled={!page} title="With this, you can also save it as a PDF" onClick={() => frame.current?.contentWindow?.print()}>Print</button>
          <button type="button" className="primary" disabled={!page} title="One file that opens in every browser" onClick={() => download(new Blob([page], { type: 'text/html' }), reportName(about.filename, x.question))}><Icon name="download" /> Save report</button>
        </span>
      )}>
        {error && <Notice tone="error">{error.message}</Notice>}
        {/* It is made of texts of others. No script can run in this frame. */}
        {page ? <iframe ref={frame} title="Report" srcDoc={page} onLoad={(e) => followLinks(e.currentTarget.contentDocument!)} sandbox="allow-same-origin allow-modals allow-popups allow-popups-to-escape-sandbox" /> : <Spinner label="Reading the curves" />}
      </Dialog>
    </>
  )
}
