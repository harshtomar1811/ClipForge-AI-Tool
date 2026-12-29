import type { ComponentProps, ReactNode } from 'react'

import { filled } from '@/lib/filled'
import { cn } from '@/lib/utils'

/** The browser's own slider with a name and a value: it works with every keyboard. */
export function Slider({
  label,
  shown,
  className,
  min = 0,
  max = 100,
  value,
  onChange,
  ...props
}: Omit<ComponentProps<'input'>, 'onChange' | 'type' | 'min' | 'max' | 'value'> & {
  label: ReactNode
  min?: number
  max?: number
  value: number
  /** The value in words, for example "4.6%". */
  shown: string
  onChange: (value: number) => void
}) {
  return (
    <label className={cn('grid gap-2 text-sm', className)}>
      <span className="flex justify-between gap-4">
        <span>{label}</span>
        <span className="text-muted-foreground tabular-nums">{shown}</span>
      </span>
      <input
        type="range"
        aria-valuetext={shown}
        min={min}
        max={max}
        value={value}
        style={filled(value, min, max)}
        onChange={(event) => onChange(event.target.valueAsNumber)}
        className="w-full cursor-pointer"
        {...props}
      />
    </label>
  )
}
