import { UploadCloudIcon, XIcon } from 'lucide-react'
import { useId, useState, type DragEvent } from 'react'

import { useSourceOptions, type SourceOptions } from '@/api/projects'
import type { TranscriptRequest } from '@/api/transcripts'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { ImportError } from '@/features/new-project/ImportError'
import { useUpload } from '@/features/new-project/uploadContext'
import { formatBytes } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Finds problems before a single byte is sent. The backend checks everything again. */
export function findFileProblem(file: File, options: SourceOptions): string | null {
  const extension = /\.[^.]+$/.exec(file.name.toLowerCase())?.[0] ?? ''
  if (!options.extensions.includes(extension)) {
    return `${extension || 'This file type'} is not supported. Use a video such as MP4, MOV or MKV.`
  }
  if (file.size === 0) return 'This file is empty.'
  if (file.size > options.max_upload_bytes) {
    return `This file has ${formatBytes(file.size)}. The limit is ${formatBytes(options.max_upload_bytes)}.`
  }
  if (file.size > options.available_bytes) {
    return `This file needs ${formatBytes(file.size)}, but only ${formatBytes(options.available_bytes)} can be used on your disk.`
  }
  return null
}

export function FileUpload({ speech }: { speech: TranscriptRequest }) {
  const { upload, start } = useUpload()
  const options = useSourceOptions()
  const inputId = useId()
  const [isOver, setIsOver] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  if (upload.status === 'sending') return <SendingFile file={upload.file} sent={upload.sent} />

  function choose(files: FileList | null) {
    const file = files?.[0]
    if (!file || !options.data) return
    const found =
      files.length > 1 ? 'Add one video at a time.' : findFileProblem(file, options.data)
    setProblem(found)
    if (!found) start(file, { speech })
  }

  const drag = {
    onDragOver: (event: DragEvent) => {
      event.preventDefault()
      setIsOver(true)
    },
    onDragLeave: () => setIsOver(false),
    onDrop: (event: DragEvent) => {
      event.preventDefault()
      setIsOver(false)
      choose(event.dataTransfer.files)
    },
  }

  return (
    <div className="space-y-4">
      {options.error && <ErrorNotice error={options.error} />}
      {problem && <ErrorNotice error={new Error(problem)} />}
      {!problem && upload.status === 'failed' && (
        <ImportError
          error={upload.error}
          onAddAgain={() => start(upload.file, { speech, allowDuplicate: true })}
        />
      )}
      <label
        htmlFor={inputId}
        {...drag}
        className={cn(
          'flex cursor-pointer flex-col items-center gap-4 rounded-xl border-2 border-dashed border-input px-6 py-16 text-center transition-colors hover:border-ring hover:bg-muted/40 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring',
          isOver && 'border-ring bg-accent',
        )}
      >
        <input
          id={inputId}
          type="file"
          className="sr-only"
          accept={options.data?.extensions.join(',')}
          disabled={!options.data}
          onChange={(event) => {
            choose(event.target.files)
            event.target.value = '' // So the same file can be chosen again.
          }}
        />
        <span className="grid size-14 place-items-center rounded-full bg-primary/20 text-primary-text">
          <UploadCloudIcon aria-hidden className="size-7" />
        </span>
        <span className="space-y-1">
          <span className="block font-medium">Drop a video here, or click to choose one</span>
          <span className="block text-sm text-muted-foreground">
            MP4, MOV, MKV, WebM or AVI
            {options.data && `, up to ${formatBytes(options.data.max_upload_bytes)}`}
          </span>
        </span>
      </label>
      <p className="text-sm text-muted-foreground">
        ClipForge copies the video into its data folder on this computer. Your original file is not
        changed, and nothing goes to the internet.
      </p>
    </div>
  )
}

function SendingFile({ file, sent }: { file: File; sent: number }) {
  const { cancel } = useUpload()
  const percent = Math.floor((sent / Math.max(file.size, 1)) * 100)
  const isChecking = sent >= file.size
  return (
    <div className="space-y-4 rounded-xl border border-input p-6">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="truncate font-medium">{file.name}</p>
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {isChecking ? 'Checking the video' : 'Copying into your data folder'}
          </p>
        </div>
        <Button variant="destructive" size="sm" onClick={cancel}>
          <XIcon />
          Cancel
        </Button>
      </div>
      <Progress value={percent} aria-label="Upload progress" />
      <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
        <span>
          {formatBytes(Math.min(sent, file.size))} of {formatBytes(file.size)}
        </span>
        <span>{percent}%</span>
      </div>
      <p className="text-sm text-muted-foreground">
        You can open other pages meanwhile. Keep this browser tab open.
      </p>
    </div>
  )
}
