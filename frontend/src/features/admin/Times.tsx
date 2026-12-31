import { useState } from 'react'
import type { FileTimesDay, Report } from '../../api/types'
import { formatBytes, formatCount, formatWhen } from '../../shared/format'
import { formatName, Icon } from '../../shared/ui'
import { DayChart } from './charts'
import { calendar, formatDay, formatSpeed, formatTook, type Point, speedOf, timesTable, timesTotal } from './report'
import { save } from './save'

const took = (seconds: number | null) => (seconds === null ? '–' : formatTook(seconds))
const average = (seconds: number, n: number) => (n ? formatTook(seconds / n) : '–')
const speed = (bytes: number, seconds: number) => {
  const found = speedOf(bytes, seconds)
  return found === null ? '–' : formatSpeed(found)
}
const CATALOG = 'At first, only the list of signals is read from these files, so there is no speed. The signals are prepared when somebody opens them.'

/** How long files need until people can work with them. */
export function Times({ report: { times, days } }: { report: Report }) {
  const [order, setOrder] = useState<'latest' | 'slowest'>('latest')
  const all = timesTotal(times)
  const points = calendar<FileTimesDay>({ days, since: times.since, history: times.history })
  const files = (n: number) => `${formatCount(n)} ${n === 1 ? 'file' : 'files'}`
  const chart = (label: string, bytes: 'upload_bytes' | 'whole_bytes', seconds: 'upload_seconds' | 'whole_seconds', nothing: string) => (
    <DayChart points={points} kind="columns" speed label={label} value={(p) => (p.row ? speedOf(p.row[bytes], p.row[seconds]) : null)}
      about={(p: Point<FileTimesDay>) => (p.row?.[bytes] ? `${formatBytes(p.row[bytes])} in ${formatTook(p.row[seconds])}` : nothing)} />
  )
  return (
    <section className="times">
      <div className="files-head">
        <h3>Upload and reading times</h3>
        <span className="muted">{files(all.files)} with {formatBytes(all.size_bytes)}{all.files > 0 && `. On average ${average(all.upload_seconds, all.uploads)} for the upload, ${average(all.wait_seconds, all.files)} waiting and ${average(all.read_seconds, all.files)} reading`}</span>
        <span className="spacer" />
        <button type="button" disabled={!all.files} title="The latest and the slowest files" onClick={() => save('file_times', timesTable(times))}><Icon name="download" /> Save as CSV</button>
      </div>
      {!all.files ? <p className="card empty">No file was read in this time.{!times.since && ' The times are measured from now on.'}</p> : (
        <>
          <div className="cards">
            <section className="card">
              <h3>Upload speed per day</h3>
              <p className="muted small">Bytes per second, from the browser to the server.{times.since && ` Measured since ${formatDay(times.since)}.`}</p>
              {chart('Upload speed per day', 'upload_bytes', 'upload_seconds', 'Nothing was uploaded')}
            </section>
            <section className="card">
              <h3>Reading speed of bus logs per day</h3>
              <p className="muted small">Bytes per second. BLF and ASC files are read from the beginning to the end.</p>
              {chart('Reading speed of bus logs per day', 'whole_bytes', 'whole_seconds', 'No bus log was read')}
            </section>
          </div>
          <table className="report-table ai-uses">
            <thead>
              <tr>
                <th>Format</th><th className="right">Files</th><th className="right">Size</th><th className="right">Upload</th><th className="right">Upload speed</th>
                <th className="right" title="Until the server had time for the file">Waiting</th><th className="right">Reading</th><th className="right">Longest reading</th><th className="right">Reading speed</th>
                <th className="right" title="For a group of signals, when somebody looks at them for the first time">Preparing signals</th>
              </tr>
            </thead>
            <tbody>
              {times.formats.map((x) => (
                <tr key={x.format}>
                  <td><b>{formatName(x.format)}</b></td><td className="right">{formatCount(x.files)}</td><td className="right">{formatBytes(x.size_bytes)}</td>
                  <td className="right">{average(x.upload_seconds, x.uploads)}</td><td className="right">{speed(x.upload_bytes, x.upload_seconds)}</td>
                  <td className="right">{average(x.wait_seconds, x.files)}</td><td className="right">{average(x.read_seconds, x.files)}</td><td className="right">{x.files ? formatTook(x.read_longest) : '–'}</td>
                  <td className="right" title={x.whole_bytes || x.format === 'zip' ? undefined : CATALOG}>{speed(x.whole_bytes, x.whole_seconds)}</td><td className="right">{average(x.prepare_seconds, x.prepared)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">Times are the average of a file, and of a group of signals under Preparing signals.</p>
          <div className="files-head times-files">
            <h4>Files</h4>
            <div className="segmented" role="group" aria-label="Which files">
              <button type="button" aria-pressed={order === 'latest'} onClick={() => setOrder('latest')}>Latest</button>
              <button type="button" aria-pressed={order === 'slowest'} onClick={() => setOrder('slowest')}>Slowest</button>
            </div>
          </div>
          <table className="report-table ai-uses">
            <thead><tr><th>Recording</th><th className="right">Ready</th><th className="right">Size</th><th className="right">Upload</th><th className="right">Waiting</th><th className="right">Reading</th><th className="right">Preparing signals</th></tr></thead>
            <tbody>
              {times[order].map((x) => (
                <tr key={x.id}>
                  <td>{x.filename === null ? <span className="muted">{formatName(x.format)}, deleted</span> : <b>{x.filename}</b>}{x.workspace && <div className="muted small">{x.workspace}</div>}</td>
                  <td className="right">{formatWhen(x.at)}</td><td className="right">{formatBytes(x.size_bytes)}</td><td className="right">{took(x.upload_seconds)}</td>
                  <td className="right">{took(x.wait_seconds)}</td><td className="right">{took(x.read_seconds)}</td><td className="right">{took(x.prepare_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}
