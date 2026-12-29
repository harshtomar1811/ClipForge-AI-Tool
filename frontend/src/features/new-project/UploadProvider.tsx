import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { ApiError } from '@/api/client'
import { projectsKey } from '@/api/projects'
import { uploadVideo } from '@/api/upload'
import {
  UploadContext,
  type UploadOptions,
  type UploadState,
} from '@/features/new-project/uploadContext'

/**
 * Keeps the running upload above all pages, so you can look at other pages while
 * a large file is on its way.
 */
export function UploadProvider({ children }: { children: ReactNode }) {
  const [upload, setUpload] = useState<UploadState>({ status: 'idle' })
  const running = useRef<AbortController | null>(null)
  const client = useQueryClient()

  const start = useCallback(
    async (file: File, { speech, clips, allowDuplicate = false }: UploadOptions) => {
      if (running.current) return
      const controller = new AbortController()
      running.current = controller
      setUpload({ status: 'sending', file, sent: 0 })
      try {
        const project = await uploadVideo(file, {
          speech,
          clips,
          allowDuplicate,
          signal: controller.signal,
          onProgress: (sent) => setUpload({ status: 'sending', file, sent }),
        })
        setUpload({ status: 'done', file, projectId: project.id })
        await client.invalidateQueries({ queryKey: projectsKey })
      } catch (error) {
        setUpload(
          error instanceof ApiError ? { status: 'failed', file, error } : { status: 'idle' },
        )
      } finally {
        running.current = null
      }
    },
    [client],
  )

  const isSending = upload.status === 'sending'
  useEffect(() => {
    if (!isSending) return
    // The browser asks before it closes the tab and throws the upload away.
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [isSending])

  const value = useMemo(
    () => ({
      upload,
      start: (file: File, options: UploadOptions) => void start(file, options),
      cancel: () => running.current?.abort(),
      dismiss: () => setUpload({ status: 'idle' }),
    }),
    [upload, start],
  )
  return <UploadContext value={value}>{children}</UploadContext>
}
