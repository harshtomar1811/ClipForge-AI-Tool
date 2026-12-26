import { AlertDialog } from 'radix-ui'
import type { ReactNode } from 'react'

import { Button } from '@/components/ui/button'

/** Asks before something that cannot be undone. `children` is the button that opens it. */
export function ConfirmDialog({
  title,
  text,
  action,
  onConfirm,
  children,
}: {
  title: string
  text: string
  action: string
  onConfirm: () => void
  children: ReactNode
}) {
  return (
    <AlertDialog.Root>
      <AlertDialog.Trigger asChild>{children}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-background/80 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-1/2 space-y-6 rounded-xl border bg-popover p-6">
          <div className="space-y-2">
            <AlertDialog.Title className="font-semibold">{title}</AlertDialog.Title>
            <AlertDialog.Description className="text-sm wrap-anywhere text-muted-foreground">
              {text}
            </AlertDialog.Description>
          </div>
          <div className="flex justify-end gap-3">
            <AlertDialog.Cancel asChild>
              <Button variant="outline">Keep it</Button>
            </AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <Button variant="destructive" onClick={onConfirm}>
                {action}
              </Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}
