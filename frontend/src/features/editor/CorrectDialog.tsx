import { useState } from 'react'

import { useCorrectSentence, type TimelineSentence } from '@/api/editor'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'

/** Corrects one sentence of the transcript. Captions use the new words at once. */
export function CorrectDialog({
  sentence,
  onClose,
}: {
  sentence: TimelineSentence
  onClose: () => void
}) {
  const [text, setText] = useState(sentence.text)
  const correct = useCorrectSentence()
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent
        title="Correct this sentence"
        description="For words that were understood wrongly. This changes the transcript, also for other clips. To leave words out of this clip, cut them out instead."
      >
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            correct.mutate({ id: sentence.id, text }, { onSuccess: onClose })
          }}
        >
          <textarea
            aria-label="Text of the sentence"
            rows={4}
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="w-full rounded-md border border-input bg-background p-3 text-sm leading-6"
          />
          {correct.error && <ErrorNotice error={correct.error} />}
          <Button type="submit" disabled={!text.trim() || correct.isPending}>
            Save the correction
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
