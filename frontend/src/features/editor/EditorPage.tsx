import { ArrowLeftIcon, FrameIcon } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { useClipEdit, type ClipEdit } from '@/api/exports'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ClipStrip } from '@/features/editor/ClipStrip'
import { ConflictDialog } from '@/features/editor/ConflictDialog'
import { EditorContext, type Editor } from '@/features/editor/editorContext'
import { EditorHeader } from '@/features/editor/EditorHeader'
import { CaptionsPanel } from '@/features/editor/panels/CaptionsPanel'
import { CropPanel, MissingFrame } from '@/features/editor/panels/CropPanel'
import { CutsPanel } from '@/features/editor/panels/CutsPanel'
import { ExportPanel } from '@/features/editor/panels/ExportPanel'
import { StylePanel } from '@/features/editor/panels/StylePanel'
import { PreviewPane } from '@/features/editor/PreviewPane'
import { TextPanel } from '@/features/editor/TextPanel'
import { TimelineTrack } from '@/features/editor/TimelineTrack'
import { useEditorState } from '@/features/editor/useEditorState'
import { useShortcuts } from '@/features/editor/useShortcuts'
import { useMediaQuery } from '@/lib/useMediaQuery'

/** The editor of one clip. Without a vertical frame there is nothing to edit yet. */
export function EditorPage() {
  const { projectId = '', clipId = '' } = useParams()
  const edit = useClipEdit(clipId)
  // After a conflict, everything starts again with what the other tab has saved.
  const [round, setRound] = useState(0)
  const { refetch } = edit
  const reload = useCallback(() => void refetch().then(() => setRound((old) => old + 1)), [refetch])
  if (edit.error && !edit.data) {
    return (
      <div className="p-6">
        <ErrorNotice error={edit.error} />
      </div>
    )
  }
  if (!edit.data || !edit.isFetchedAfterMount) {
    return <Skeleton className="m-6 h-[calc(100dvh-3rem)] rounded-xl" />
  }
  if (!edit.data.is_framed || !edit.data.plan) {
    return (
      <div className="space-y-6 p-4 sm:p-6 lg:p-8">
        <Link
          to={`/clips/${projectId}?view=accepted`}
          className="inline-flex items-center gap-2 rounded-sm text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeftIcon aria-hidden className="size-4" />
          Accepted clips
        </Link>
        <PageHeader title={edit.data.title} />
        <EmptyState
          icon={FrameIcon}
          title="No vertical frame yet"
          text="Before a clip can be edited, ClipForge must know what to show on a vertical screen."
        >
          <Button asChild>
            <Link to={`/clips/${projectId}/${clipId}`}>Frame this clip</Link>
          </Button>
        </EmptyState>
      </div>
    )
  }
  return <ClipEditor key={`${clipId}-${round}`} edit={edit.data} onReload={reload} />
}

function ClipEditor({ edit, onReload }: { edit: ClipEdit; onReload: () => void }) {
  const state = useEditorState(edit)
  const { editor, words } = state
  useShortcuts(editor, state)
  // The timeline and the text need space. On a phone you can look, choose and export.
  const isWide = useMediaQuery('(min-width: 1024px)')

  useEffect(() => {
    const old = document.title
    document.title = `${edit.title}, ClipForge AI`
    return () => {
      document.title = old
    }
  }, [edit.title])

  return (
    <EditorContext value={editor}>
      <div className="flex min-h-dvh flex-col lg:h-dvh lg:min-h-160">
        <EditorHeader state={state} />
        {(state.planError ?? state.saveError) && (
          <div className="px-4 pt-3">
            <ErrorNotice error={(state.planError ?? state.saveError)!} />
          </div>
        )}
        {isWide ? (
          <>
            <div className="grid min-h-0 flex-1 grid-cols-[5rem_minmax(12rem,1fr)_auto_19rem] xl:grid-cols-[6rem_minmax(16rem,1fr)_auto_22rem]">
              <ClipStrip />
              <TextPanel words={words} notice={state.notice} />
              <PreviewPane className="border-l p-4" />
              <Panels editor={editor} onReframed={state.reframed} className="min-h-0 border-l" />
            </div>
            <TimelineTrack words={words} />
          </>
        ) : (
          <div className="mx-auto w-full max-w-md space-y-6 p-4">
            <PreviewPane />
            <Panels editor={editor} onReframed={state.reframed} isSmall />
            <p className="text-xs text-muted-foreground">
              Trimming and cutting by text need a window that is at least 1024 pixels wide.
            </p>
          </div>
        )}
      </div>
      {editor.saveStatus === 'conflict' && (
        <ConflictDialog onKeepMine={state.keepMine} onReload={onReload} />
      )}
    </EditorContext>
  )
}

const TABS = [
  { value: 'captions', label: 'Captions' },
  { value: 'style', label: 'Style' },
  { value: 'cuts', label: 'Cuts' },
  { value: 'crop', label: 'Crop' },
  { value: 'export', label: 'Export' },
] as const

export type EditorTab = (typeof TABS)[number]['value']

function Panels({
  editor,
  onReframed,
  isSmall = false,
  className,
}: {
  editor: Editor
  onReframed: () => void
  isSmall?: boolean
  className?: string
}) {
  // In the address, so that a reload keeps your place.
  const [query, setQuery] = useSearchParams()
  const tab = TABS.find(({ value }) => value === query.get('tab'))?.value ?? 'captions'
  const content = isSmall ? 'pt-4' : 'min-h-0 flex-1 overflow-y-auto p-4'
  return (
    <Tabs
      value={tab}
      onValueChange={(next) => {
        editor.tryPart(null)
        setQuery({ tab: next }, { replace: true })
      }}
      className={className ? `flex flex-col ${className}` : undefined}
    >
      <div className={isSmall ? undefined : 'border-b p-3'}>
        <TabsList aria-label="What to change">
          {TABS.map(({ value, label }) => (
            <TabsTrigger key={value} value={value} className="px-1.5">
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
      </div>
      <TabsContent value="captions" className={content}>
        <CaptionsPanel />
      </TabsContent>
      <TabsContent value="style" className={content}>
        <StylePanel />
      </TabsContent>
      <TabsContent value="cuts" className={content}>
        <div className="space-y-5">
          <MissingFrame onReframed={onReframed} />
          <CutsPanel />
        </div>
      </TabsContent>
      <TabsContent value="crop" className={content}>
        <CropPanel onReframed={onReframed} />
      </TabsContent>
      <TabsContent value="export" className={content}>
        <div className="space-y-5">
          <MissingFrame onReframed={onReframed} />
          <ExportPanel />
        </div>
      </TabsContent>
    </Tabs>
  )
}
