import { useCaptionOptions, type CaptionStyle } from '@/api/editor'
import { useCaptionTemplates } from '@/api/exports'
import { useEditor } from '@/features/editor/editorContext'

/** The caption style of this clip: a saved one, with your changes on top. */
export function useLook() {
  const { choices, change, plan } = useEditor()
  const templates = useCaptionTemplates().data ?? []
  const options = useCaptionOptions().data
  const template = templates.find(({ id }) => id === choices.captions)
  // Not from the plan: it is a moment behind, and a quick second change would lose the first.
  const look: CaptionStyle | null =
    choices.captions === null ? null : (choices.look ?? template?.style ?? plan.style)

  const setLook = (changes: Partial<CaptionStyle>, merge?: string) => {
    if (look) change({ look: { ...look, ...changes } }, merge)
  }
  const useTemplate = (id: string) => change({ captions: id, look: null })
  return {
    look,
    setLook,
    templates,
    template,
    useTemplate,
    options,
    isChanged: choices.look !== null,
    turnOn: () => change({ captions: templates[0]?.id ?? 'bold' }),
  }
}
