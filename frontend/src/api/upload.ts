import { ApiError, toApiError } from '@/api/client'
import type { HighlightRequest } from '@/api/highlights'
import type { ProjectDetail } from '@/api/projects'
import type { TranscriptRequest } from '@/api/transcripts'

/**
 * Sends a video file and reports progress.
 *
 * `fetch` cannot report how much has been sent, so this uses the older
 * XMLHttpRequest. The browser reads the file from the disk in small pieces.
 */
export function uploadVideo(
  file: File,
  options: {
    allowDuplicate: boolean
    speech: TranscriptRequest
    clips: HighlightRequest | null
    signal: AbortSignal
    onProgress: (sentBytes: number) => void
  },
): Promise<ProjectDetail> {
  const query = new URLSearchParams({ file_name: file.name })
  query.set('language', options.speech.language)
  if (options.speech.speaker_count) {
    query.set('speaker_count', String(options.speech.speaker_count))
  }
  if (options.clips) query.set('find_clips', JSON.stringify(options.clips))
  if (options.allowDuplicate) query.set('allow_duplicate', 'true')

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `/api/v1/projects/upload?${query}`)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.responseType = 'json'
    xhr.upload.addEventListener('progress', (event) => options.onProgress(event.loaded))
    xhr.addEventListener('load', () => {
      if (xhr.status === 201) resolve(xhr.response as ProjectDetail)
      else reject(toApiError(xhr.status, xhr.response))
    })
    xhr.addEventListener('error', () =>
      reject(
        new ApiError(
          0,
          'interrupted',
          'The upload was interrupted. Check that ClipForge is still running, then try again.',
        ),
      ),
    )
    xhr.addEventListener('abort', () => reject(new DOMException('Cancelled', 'AbortError')))
    options.signal.addEventListener('abort', () => xhr.abort())
    xhr.send(file)
  })
}
