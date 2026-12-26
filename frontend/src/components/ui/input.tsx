import type { ComponentProps } from 'react'

import { cn } from '@/lib/utils'

const look =
  'h-10 w-full rounded-md border border-input bg-background px-3 text-sm placeholder:text-muted-foreground disabled:opacity-50'

export function Input({ className, ...props }: ComponentProps<'input'>) {
  return <input data-slot="input" className={cn(look, className)} {...props} />
}

/** The browser's own menu: it works with keyboard, touch and screen readers. */
export function Select({ className, ...props }: ComponentProps<'select'>) {
  return <select data-slot="select" className={cn(look, 'cursor-pointer', className)} {...props} />
}
