import type { KeyboardEvent } from 'react'

/** Tabs of the details. The arrow keys go from one to the next. */
export function Tabs<T extends string>({ label, tabs, chosen, choose }: { label: string; tabs: { id: T; name: string }[]; chosen: T; choose: (to: T) => void }) {
  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!step) return
    e.preventDefault()
    const to = (tabs.findIndex((t) => t.id === chosen) + step + tabs.length) % tabs.length
    choose(tabs[to]!.id)
    e.currentTarget.querySelectorAll<HTMLElement>('[role=tab]')[to]!.focus()
  }
  return (
    <div className="tabs detail-tabs" role="tablist" aria-label={label} onKeyDown={move}>
      {tabs.map((t) => <button key={t.id} type="button" role="tab" aria-selected={t.id === chosen} tabIndex={t.id === chosen ? 0 : -1} onClick={() => choose(t.id)}>{t.name}</button>)}
    </div>
  )
}
