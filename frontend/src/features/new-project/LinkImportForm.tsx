import { DownloadIcon } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'

import { useImportLink, type LinkImport } from '@/api/projects'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { ImportError } from '@/features/new-project/ImportError'
import type { UploadOptions } from '@/features/new-project/uploadContext'

type Height = NonNullable<LinkImport['max_height']>

const QUALITIES: { value: Height; label: string }[] = [
  { value: 720, label: '720p, small file' },
  { value: 1080, label: '1080p, recommended' },
  { value: 1440, label: '1440p' },
  { value: 2160, label: '2160p (4K), very large file' },
]

export function LinkImportForm({
  wishes: { speech, clips },
}: {
  wishes: Pick<UploadOptions, 'speech' | 'clips'>
}) {
  const [url, setUrl] = useState('')
  const [height, setHeight] = useState<Height>(1080)
  const [hasRights, setHasRights] = useState(false)
  const importLink = useImportLink()
  const navigate = useNavigate()

  function send(allowDuplicate: boolean) {
    importLink.mutate(
      {
        url,
        title: '',
        max_height: height,
        rights_confirmed: true,
        allow_duplicate: allowDuplicate,
        ...speech,
        find_clips: clips,
      },
      { onSuccess: (project) => navigate(`/projects/${project.id}`) },
    )
  }

  return (
    <form
      className="space-y-6"
      onSubmit={(event: FormEvent) => {
        event.preventDefault()
        send(false)
      }}
    >
      {importLink.error && <ImportError error={importLink.error} onAddAgain={() => send(true)} />}

      <div className="grid gap-4 md:grid-cols-[1fr_16rem]">
        <label className="grid gap-2 text-sm font-medium">
          <span>Link of the video</span>
          <Input
            type="text"
            inputMode="url"
            autoComplete="off"
            required
            placeholder="https://www.youtube.com/watch?v="
            value={url}
            onChange={(event) => setUrl(event.target.value)}
          />
        </label>
        <label className="grid gap-2 text-sm font-medium">
          <span>Highest quality</span>
          <Select
            value={height}
            onChange={(event) => setHeight(Number(event.target.value) as Height)}
          >
            {QUALITIES.map((quality) => (
              <option key={quality.value} value={quality.value}>
                {quality.label}
              </option>
            ))}
          </Select>
        </label>
      </div>

      <label className="flex cursor-pointer gap-3 rounded-lg border border-input p-4 text-sm">
        <input
          type="checkbox"
          required
          className="mt-0.5 size-4 shrink-0 accent-primary"
          checked={hasRights}
          onChange={(event) => setHasRights(event.target.checked)}
        />
        <span className="space-y-1">
          <span className="block font-medium">
            This is my own video, or I have permission to use it.
          </span>
          <span className="block text-muted-foreground">
            YouTube&apos;s terms restrict downloading, even of your own videos. If you still have
            the original file, upload that instead. It also has better quality.
          </span>
        </span>
      </label>

      <Button type="submit" disabled={!url.trim() || !hasRights || importLink.isPending}>
        <DownloadIcon />
        {importLink.isPending ? 'Adding' : 'Add this video'}
      </Button>
    </form>
  )
}
