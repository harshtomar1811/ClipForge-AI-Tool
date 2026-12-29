import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'

import type { HighlightRequest } from '@/api/highlights'
import { useSourceOptions } from '@/api/projects'
import { PageHeader } from '@/components/PageHeader'
import { SegmentedControl } from '@/components/SegmentedControl'
import { DEFAULT_SPEECH, SpeechOptions } from '@/components/SpeechOptions'
import { Card } from '@/components/ui/card'
import { ClipOptions, DEFAULT_CLIPS } from '@/features/new-project/ClipOptions'
import { FileUpload } from '@/features/new-project/FileUpload'
import { LinkImportForm } from '@/features/new-project/LinkImportForm'
import { useUpload } from '@/features/new-project/uploadContext'

type Source = 'file' | 'link'

const SOURCES: { value: Source; label: string }[] = [
  { value: 'file', label: 'Upload a file' },
  { value: 'link', label: 'YouTube link' },
]

export function NewProjectPage() {
  const [source, setSource] = useState<Source>('file')
  const [speech, setSpeech] = useState(DEFAULT_SPEECH)
  const [clips, setClips] = useState<HighlightRequest | null>(DEFAULT_CLIPS)
  const options = useSourceOptions()
  const { upload, dismiss } = useUpload()
  const navigate = useNavigate()

  const finishedProject = upload.status === 'done' ? upload.projectId : null
  useEffect(() => {
    if (!finishedProject) return
    dismiss()
    void navigate(`/projects/${finishedProject}`)
  }, [finishedProject, dismiss, navigate])

  // Links can be switched off in .env. Then there is nothing to choose.
  const hasLinks = options.data?.youtube_links_enabled ?? true
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader title="New project" description="Every project starts with one long video." />
      <Card aria-label="Speech" className="sm:p-6">
        <SpeechOptions value={speech} onChange={setSpeech} />
      </Card>
      <Card aria-label="Clips" className="sm:p-6">
        <ClipOptions value={clips} onChange={setClips} />
      </Card>
      <Card aria-label="Add a video" className="space-y-6 sm:p-6">
        {hasLinks && (
          <SegmentedControl
            label="Where the video comes from"
            options={SOURCES}
            value={source}
            onChange={setSource}
          />
        )}
        {source === 'link' && hasLinks ? (
          <LinkImportForm wishes={{ speech, clips }} />
        ) : (
          <FileUpload wishes={{ speech, clips }} />
        )}
      </Card>
    </div>
  )
}
