import { DownloadIcon } from 'lucide-react'
import { useState } from 'react'

import { isRunning, useRenderClip, type RenderSettings } from '@/api/exports'
import { CheckOption } from '@/components/CheckOption'
import { ErrorNotice } from '@/components/ErrorNotice'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Button } from '@/components/ui/button'
import { useEditor } from '@/features/editor/editorContext'
import { FinishedExports } from '@/features/editor/panels/FinishedExports'
import { Versions } from '@/features/editor/panels/Versions'
import { formatDuration } from '@/lib/format'

/** The last step: how the file should be, and the finished files. */
export function ExportPanel() {
  const { edit, choices, plan, change, saveNow } = useEditor()
  const [settings, setSettings] = useState<RenderSettings>({
    height: 1920,
    quality: 'fast',
    frame_rate: 'source',
  })
  const [saveError, setSaveError] = useState<Error | null>(null)
  const render = useRenderClip(edit.id)
  const size = edit.sizes.find((option) => option.height === settings.height)

  const start = async () => {
    setSaveError(null)
    try {
      await saveNow()
    } catch (error) {
      setSaveError(error as Error)
      return
    }
    render.mutate({ ...settings, choices })
  }

  return (
    <div className="space-y-6">
      <div className="space-y-5">
        <Choice label="Size">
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
        </Choice>
        <Choice label="Quality">
          <SegmentedControl
            label="Quality"
            options={[
              { value: 'fast', label: 'Fast' },
              { value: 'best', label: 'Best' },
            ]}
            value={settings.quality}
            onChange={(quality) => setSettings({ ...settings, quality })}
          />
        </Choice>
        {edit.frame_rate > 31 && (
          <Choice label="Pictures per second">
            <SegmentedControl
              label="Pictures per second"
              options={[
                { value: 'source', label: String(Math.round(edit.frame_rate)) },
                { value: '30', label: '30' },
              ]}
              value={settings.frame_rate}
              onChange={(rate) => setSettings({ ...settings, frame_rate: rate })}
            />
          </Choice>
        )}
        <CheckOption
          label="Slow zooms"
          text={
            choices.zooms && plan.zooms.length === 0
              ? 'No good moment for a zoom was found in this clip.'
              : 'The picture comes a little closer at important words.'
          }
          isOn={choices.zooms}
          onChange={(zooms) => change({ zooms })}
        />
        <CheckOption
          label="Even loudness"
          text="Quiet recordings get louder, loud ones quieter. You hear this only in the finished file."
          isOn={choices.even_loudness}
          onChange={(even_loudness) => change({ even_loudness })}
        />
      </div>
      <div className="space-y-1 text-xs text-muted-foreground">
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
      {(saveError ?? render.error) && <ErrorNotice error={(saveError ?? render.error)!} />}
      <Button className="w-full" disabled={render.isPending} onClick={() => void start()}>
        <DownloadIcon />
        {edit.renders.some(isRunning) ? 'Export this too' : 'Export'}
      </Button>
      <FinishedExports renders={edit.renders} />
      <Versions />
    </div>
  )
}

function Choice({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p aria-hidden className="text-sm">
        {label}
      </p>
      {children}
    </div>
  )
}
