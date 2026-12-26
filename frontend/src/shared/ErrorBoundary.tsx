import { Component, type ReactNode } from 'react'
import { formatBuilt } from './format'
import { Notice } from './ui'

/** Without this, React removes the whole page when something in it fails, and the screen is empty. */
export class ErrorBoundary extends Component<{ children: ReactNode; report?: (error: Error) => void }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) }
  }
  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div className="center">
        <Notice tone="error">This page could not be shown: {error.message}</Notice>
        <p>Your files are safe. If the browser translates this page, turn the translation off.</p>
        <button type="button" className="primary" onClick={() => location.reload()}>Load the page again</button>
        {this.props.report && <button type="button" onClick={() => this.props.report!(error)}>Report this problem</button>}
        <a href="#/">Back to all files</a>
        <details>
          <summary>Technical details</summary>
          <pre>{`Version of ${formatBuilt(__BUILT__)}\n${error.stack ?? error.message}`}</pre>
        </details>
      </div>
    )
  }
}
