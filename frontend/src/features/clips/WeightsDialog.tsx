import { useState, type ReactNode } from 'react'

import {
  useChangeWeights,
  useHighlightOptions,
  type Criterion,
  type HighlightRun,
  type Weights,
} from '@/api/highlights'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTrigger } from '@/components/ui/dialog'

/** Changes how much each question counts. The ranking follows at once. */
export function WeightsDialog({
  projectId,
  run,
  children,
}: {
  projectId: string
  run: HighlightRun
  children: ReactNode
}) {
  const [isOpen, setIsOpen] = useState(false)
  const criteria = useHighlightOptions().data?.criteria ?? []
  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent
        title="What matters most?"
        description="Change how much each question counts. ClipForge ranks the clips again, without asking the language model."
      >
        <WeightsForm
          projectId={projectId}
          run={run}
          criteria={criteria}
          onDone={() => setIsOpen(false)}
        />
      </DialogContent>
    </Dialog>
  )
}

function WeightsForm({
  projectId,
  run,
  criteria,
  onDone,
}: {
  projectId: string
  run: HighlightRun
  criteria: Criterion[]
  onDone: () => void
}) {
  const [weights, setWeights] = useState(run.weights as Weights)
  const change = useChangeWeights(projectId, run.id)
  // Without a topic, that question has no answer and does not count.
  const shown = criteria.filter((item) => item.id !== 'relevance' || run.topic)
  const total = shown.reduce((sum, item) => sum + weights[item.id], 0)

  return (
    <form
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault()
        change.mutate(weights, { onSuccess: onDone })
      }}
    >
      <div className="space-y-4">
        {shown.map((item) => (
          <label key={item.id} className="grid gap-1.5 text-sm">
            <span className="flex justify-between gap-4">
              <span className="font-medium">{item.label}</span>
              <span className="text-muted-foreground tabular-nums">
                {total > 0 ? Math.round((100 * weights[item.id]) / total) : 0}%
              </span>
            </span>
            <input
              type="range"
              min={0}
              max={0.5}
              step={0.01}
              aria-label={item.label}
              value={weights[item.id]}
              onChange={(event) =>
                setWeights({ ...weights, [item.id]: event.target.valueAsNumber })
              }
              style={{
                background: `linear-gradient(to right, var(--primary-text) ${weights[item.id] * 200}%, var(--input) 0)`,
              }}
              className="my-1.5 h-1.5 w-full cursor-pointer appearance-none rounded-full [&::-moz-range-thumb]:size-4 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-foreground [&::-webkit-slider-thumb]:size-4 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-foreground"
            />
            <span className="text-xs text-muted-foreground">{item.question}</span>
          </label>
        ))}
      </div>
      {change.error && <ErrorNotice error={change.error} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={change.isPending || total === 0}>
          Rank again
        </Button>
        <Button
          variant="outline"
          onClick={() =>
            setWeights(
              Object.fromEntries(criteria.map((item) => [item.id, item.weight])) as Weights,
            )
          }
        >
          Usual values
        </Button>
      </div>
    </form>
  )
}
