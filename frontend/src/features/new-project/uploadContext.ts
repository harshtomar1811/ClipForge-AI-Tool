import { createContext, use } from 'react'

import type { ApiError } from '@/api/client'

export type UploadState =
  | { status: 'idle' }
  // All bytes are sent when `sent` reaches `file.size`. The backend then checks the video.
  | { status: 'sending'; file: File; sent: number }
  | { status: 'done'; file: File; projectId: string }
  | { status: 'failed'; file: File; error: ApiError }

type UploadContextValue = {
  upload: UploadState
  start: (file: File, options?: { allowDuplicate?: boolean }) => void
  cancel: () => void
  dismiss: () => void
}

export const UploadContext = createContext<UploadContextValue | null>(null)

export function useUpload() {
  const value = use(UploadContext)
  if (!value) throw new Error('useUpload only works inside UploadProvider')
  return value
}
