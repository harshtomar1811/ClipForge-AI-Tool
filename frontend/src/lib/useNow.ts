import { useEffect, useState } from 'react'

/** The current time, again and again, for things that are still running. */
export function useNow(isRunning: boolean, milliseconds = 1_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!isRunning) return
    const timer = setInterval(() => setNow(Date.now()), milliseconds)
    return () => clearInterval(timer)
  }, [isRunning, milliseconds])
  return now
}
