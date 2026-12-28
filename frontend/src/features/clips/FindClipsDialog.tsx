import { CircleCheckIcon, TriangleAlertIcon } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'

import {
  useFindHighlights,
  useHighlightOptions,
  type HighlightOptions,
  type HighlightRequest,
  type HighlightRun,
} from '@/api/highlights'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

const DEFAULTS: HighlightRequest = { min_seconds: 15, max_seconds: 90, wanted: 10, topic: '' }

/** Asks what kind of clips you want. `children` is the button that opens it. */
export function FindClipsDialog({
  projectId,
  last,
  children,
}: {
  projectId: string
  last?: HighlightRun
  children: ReactNode
}) {
  const [isOpen, setIsOpen] = useState(false)
  const [wish, setWish] = useState<HighlightRequest>(
    last
      ? {
          min_seconds: last.min_ms / 1000,
          max_seconds: last.max_ms / 1000,
          wanted: last.wanted,
          topic: last.topic,
        }
      : DEFAULTS,
  )
  const find = useFindHighlights(projectId)
  const hint = useId()
  const isTooClose = wish.max_seconds - wish.min_seconds < 5
  const set = (change: Partial<HighlightRequest>) => setWish({ ...wish, ...change })

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent
        title="Find the best moments"
        description="ClipForge reads the transcript and suggests parts that work as short clips."
      >
        <form
          className="space-y-6"
          onSubmit={(event) => {
            event.preventDefault()
            if (!isTooClose) find.mutate(wish, { onSuccess: () => setIsOpen(false) })
          }}
        >
          <div className="grid gap-4 sm:grid-cols-3">
            <NumberField
              label="Shortest, in seconds"
              min={5}
              max={175}
              value={wish.min_seconds}
              onChange={(min_seconds) => set({ min_seconds })}
              describedBy={isTooClose ? hint : undefined}
            />
            <NumberField
              label="Longest, in seconds"
              min={10}
              max={180}
              value={wish.max_seconds}
              onChange={(max_seconds) => set({ max_seconds })}
              describedBy={isTooClose ? hint : undefined}
            />
            <NumberField
              label="How many clips"
              min={1}
              max={30}
              value={wish.wanted}
              onChange={(wanted) => set({ wanted })}
            />
          </div>
          {isTooClose && (
            <p id={hint} role="alert" className="text-sm text-warning">
              The longest clip must be at least 5 seconds longer than the shortest.
            </p>
          )}
          <label className="grid gap-2 text-sm font-medium">
            <span>Topic, if you look for something special</span>
            <Input
              maxLength={200}
              placeholder="For example: prices, or his childhood"
              value={wish.topic}
              onChange={(event) => set({ topic: event.target.value })}
            />
          </label>
          <ModelState />
          {find.error && <ErrorNotice error={find.error} />}
          <Button type="submit" disabled={find.isPending || isTooClose}>
            {find.isPending ? 'Starting' : 'Find clips'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function NumberField({
  label,
  value,
  onChange,
  describedBy,
  ...limits
}: {
  label: string
  value: number
  min: number
  max: number
  onChange: (value: number) => void
  describedBy?: string
}) {
  return (
    <label className="grid content-end gap-2 text-sm font-medium">
      <span>{label}</span>
      <Input
        type="number"
        required
        aria-describedby={describedBy}
        value={Number.isNaN(value) ? '' : value}
        onChange={(event) => onChange(event.target.valueAsNumber)}
        {...limits}
      />
    </label>
  )
}

/** Says before the start whether the language model will take part. */
function ModelState() {
  const options = useHighlightOptions()
  if (!options.data) return null
  const { model, model_is_ready, problem, can_compare_meaning } = options.data
  return (
    <div className="space-y-2 text-sm text-muted-foreground">
      {model_is_ready && !problem ? (
        <p className="flex items-center gap-2">
          <CircleCheckIcon aria-hidden className="size-4 text-success" />
          {model} is ready to judge the clips.
        </p>
      ) : (
        <ModelProblem options={options.data} />
      )}
      {!can_compare_meaning && (
        <p>
          Topics are found by spelling only.{' '}
          <code className="font-mono">.\clipforge models topics</code> installs the model for it.
        </p>
      )}
    </div>
  )
}

export function ModelProblem({ options }: { options: HighlightOptions }) {
  return (
    <output className="flex items-start gap-2 text-warning">
      <TriangleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>
        {options.problem}{' '}
        {!options.model_is_ready &&
          'Clips are then chosen by measured signals only, which is less exact. '}
        {options.fix}
      </span>
    </output>
  )
}
