import { useEffect, useState } from 'react'

/** The value, once it has not changed for a moment. For work that would be wasted otherwise. */
export function useSettled<Value>(value: Value, milliseconds: number) {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), milliseconds)
    return () => clearTimeout(timer)
  }, [value, milliseconds])
  return settled
}
