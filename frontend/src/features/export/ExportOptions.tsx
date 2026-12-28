import { DownloadIcon } from 'lucide-react'
import { useState } from 'react'

import {
  isRunning,
  useRenderClip,
  type Choices,
  type ClipEdit,
  type Plan,
  type RenderSettings,
} from '@/api/exports'
import { ErrorNotice } from '@/components/ErrorNotice'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { formatDuration } from '@/lib/format'

export function ExportOptions({
  edit,
  plan,
  choices,
  isSaved,
  isSaving,
  onSave,
}: {
  edit: ClipEdit
  plan: Plan
  choices: Choices
  isSaved: boolean
  isSaving: boolean
  onSave: () => void
}) {
  const [settings, setSettings] = useState<RenderSettings>({
    height: 1920,
    quality: 'fast',
    frame_rate: 'source',
  })
  const render = useRenderClip(edit.id)
  const size = edit.sizes.find((option) => option.height === settings.height)
  return (
    <Card aria-label="Export" className="space-y-5">
      <CardTitle>Export</CardTitle>
      <div className="flex flex-wrap gap-x-8 gap-y-4">
        <div className="space-y-2">
          <p aria-hidden className="text-sm font-medium">
            Size
          </p>
          <SegmentedControl
            label="Size"
            options={[
              { value: '1920', label: 'Full HD' },
              { value: '3840', label: '4K' },
            ]}
            value={String(settings.height)}
            onChange={(height) =>
              setSettings({ ...settings, height: height === '3840' ? 3840 : 1920 })
            }
          />
        </div>
        <div className="space-y-2">
          <p aria-hidden className="text-sm font-medium">
            Quality
          </p>
          <SegmentedControl
            label="Quality"
            options={[
              { value: 'fast', label: 'Fast' },
              { value: 'best', label: 'Best' },
            ]}
            value={settings.quality}
            onChange={(quality) => setSettings({ ...settings, quality })}
          />
        </div>
        {edit.frame_rate > 31 && (
          <div className="space-y-2">
            <p aria-hidden className="text-sm font-medium">
              Pictures per second
            </p>
            <SegmentedControl
              label="Pictures per second"
              options={[
                { value: 'source', label: String(Math.round(edit.frame_rate)) },
                { value: '30', label: '30' },
              ]}
              value={settings.frame_rate}
              onChange={(rate) => setSettings({ ...settings, frame_rate: rate })}
            />
          </div>
        )}
      </div>
      <div className="space-y-1 text-sm text-muted-foreground">
        <p>
          {size?.width ?? 1080} × {settings.height} pixels, {formatDuration(plan.length_ms)} long.{' '}
          {settings.quality === 'fast'
            ? 'Made on the graphics card if it can do that.'
            : 'Made on the processor. That takes longer and looks a little better.'}
        </p>
        {size && size.enlarged > 1.05 && (
          <p className={settings.height === 3840 ? 'text-warning' : undefined}>
            {settings.height === 3840
              ? `The picture is enlarged ${size.enlarged.toFixed(1)} times. The file gets much larger, but not sharper: your video has less detail than 4K.`
              : `The picture is enlarged ${size.enlarged.toFixed(1)} times, because a vertical window shows only a part of your video.`}
          </p>
        )}
      </div>
      {render.error && <ErrorNotice error={render.error} />}
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={render.isPending} onClick={() => render.mutate({ ...settings, choices })}>
          <DownloadIcon />
          {edit.renders.some(isRunning) ? 'Export this too' : 'Export'}
        </Button>
        <Button variant="outline" disabled={isSaved || isSaving} onClick={onSave}>
          {isSaved ? 'Saved' : 'Save for later'}
        </Button>
      </div>
    </Card>
  )
}
