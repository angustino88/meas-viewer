import { useEffect, useState } from 'react'

/** While the AI is asked, which can take a minute. The seconds say that it still goes on, also for who has switched animations off. */
export function AiWaiting({ children, timed = true }: { children: string; timed?: boolean }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const start = Date.now()
    const timer = setInterval(() => setSeconds(Math.round((Date.now() - start) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <div className="ai-waiting">
      <span className="spinner" role="status"><i aria-hidden="true" />{children}</span>
      {timed && <span className="seconds" aria-hidden="true">{seconds} s</span>}
      <span className="bar" aria-hidden="true"><i /></span>
    </div>
  )
}
