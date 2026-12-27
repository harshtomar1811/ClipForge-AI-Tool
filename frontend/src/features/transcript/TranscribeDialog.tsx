import { useState, type ReactNode } from 'react'

import type { ProjectDetail } from '@/api/projects'
import { useTranscribe, type LanguageChoice, type TranscriptRequest } from '@/api/transcripts'
import { ErrorNotice } from '@/components/ErrorNotice'
import { SpeechOptions } from '@/components/SpeechOptions'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTrigger } from '@/components/ui/dialog'

/** Asks for the language and starts the work. `children` is the button that opens it. */
export function TranscribeDialog({
  project,
  children,
}: {
  project: ProjectDetail
  children: ReactNode
}) {
  const [isOpen, setIsOpen] = useState(false)
  const [speech, setSpeech] = useState<TranscriptRequest>({
    language: (project.language as LanguageChoice | null) ?? 'auto',
    speaker_count: project.speaker_count,
  })
  const transcribe = useTranscribe(project.id)

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent
        title={project.has_transcript ? 'Make the transcript again' : 'Make the transcript'}
        description={
          project.has_transcript
            ? 'Choose another language or number of people. This adds a new version. The old one stays, with your corrections.'
            : 'ClipForge writes down every word on this computer.'
        }
      >
        <form
          className="space-y-6"
          onSubmit={(event) => {
            event.preventDefault()
            transcribe.mutate(speech, { onSuccess: () => setIsOpen(false) })
          }}
        >
          <SpeechOptions value={speech} onChange={setSpeech} />
          {transcribe.error && <ErrorNotice error={transcribe.error} />}
          <Button type="submit" disabled={transcribe.isPending}>
            {transcribe.isPending ? 'Starting' : 'Start'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
