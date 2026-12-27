import { XIcon } from 'lucide-react'
import { Dialog as Radix } from 'radix-ui'
import type { ReactNode } from 'react'

import { Button } from '@/components/ui/button'

export const Dialog = Radix.Root
export const DialogTrigger = Radix.Trigger

/** A window in the middle of the page, for a short form. */
export function DialogContent({
  title,
  description,
  children,
}: {
  title: string
  description: string
  children: ReactNode
}) {
  return (
    <Radix.Portal>
      <Radix.Overlay className="fixed inset-0 z-50 bg-background/80 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
      <Radix.Content className="fixed top-1/2 left-1/2 z-50 grid max-h-[90dvh] w-[calc(100%-2rem)] max-w-xl -translate-1/2 gap-6 overflow-y-auto rounded-xl border bg-popover p-6">
        <div className="space-y-2 pr-10">
          <Radix.Title className="font-semibold">{title}</Radix.Title>
          <Radix.Description className="text-sm text-muted-foreground">
            {description}
          </Radix.Description>
        </div>
        {children}
        <Radix.Close asChild>
          <Button variant="ghost" size="icon" className="absolute top-4 right-4">
            <XIcon />
            <span className="sr-only">Close</span>
          </Button>
        </Radix.Close>
      </Radix.Content>
    </Radix.Portal>
  )
}
