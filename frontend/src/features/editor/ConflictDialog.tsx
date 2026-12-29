import { AlertDialog } from 'radix-ui'

import { Button } from '@/components/ui/button'

/** Two tabs changed the same clip. Only you know which one is right. */
export function ConflictDialog({
  onKeepMine,
  onReload,
}: {
  onKeepMine: () => void
  onReload: () => void
}) {
  return (
    <AlertDialog.Root open>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-50 bg-background/80" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-1/2 space-y-6 rounded-xl border bg-popover p-6">
          <div className="space-y-2">
            <AlertDialog.Title className="font-semibold">
              This clip was changed in another tab
            </AlertDialog.Title>
            <AlertDialog.Description className="text-sm text-muted-foreground">
              Your last changes here are not saved yet. Which ones do you want to keep?
            </AlertDialog.Description>
          </div>
          <div className="flex flex-wrap justify-end gap-3">
            <AlertDialog.Cancel asChild>
              <Button variant="outline" onClick={onReload}>
                From the other tab
              </Button>
            </AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <Button onClick={onKeepMine}>From here</Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  )
}
