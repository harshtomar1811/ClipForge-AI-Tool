import { CheckIcon, SaveIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'

import { useChangeTemplates, type CaptionOptions, type CaptionStyle } from '@/api/editor'
import { CheckOption } from '@/components/CheckOption'
import { ColourField } from '@/components/ColourField'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/input'
import { Slider } from '@/components/ui/slider'
import { fontFamily } from '@/features/editor/drawing'
import { useLook } from '@/features/editor/useLook'
import { cn } from '@/lib/utils'

/** How captions look, and your own saved styles. */
export function StylePanel() {
  const {
    look,
    setLook,
    templates,
    template,
    useTemplate: chooseTemplate,
    options,
    isChanged,
    turnOn,
  } = useLook()
  if (!look || !options) {
    return (
      <div className="space-y-3 text-sm text-muted-foreground">
        <p>This clip has no captions, so there is no style to choose.</p>
        <Button size="sm" variant="outline" onClick={turnOn}>
          Turn captions on
        </Button>
      </div>
    )
  }
  return (
    <div className="space-y-6">
      <ul aria-label="Saved styles" className="grid grid-cols-2 gap-2">
        {templates.map(({ id, name, style }) => (
          <li key={id}>
            <button
              type="button"
              aria-pressed={id === template?.id}
              aria-label={name}
              onClick={() => chooseTemplate(id)}
              className={cn(
                'w-full cursor-pointer overflow-hidden rounded-lg border border-input text-left transition-colors hover:border-ring',
                id === template?.id && 'border-ring ring-1 ring-ring',
              )}
            >
              <Sample style={style} />
              <span className="flex items-center justify-between gap-2 px-3 py-1.5 text-xs">
                {name}
                {id === template?.id && !isChanged && (
                  <CheckIcon aria-hidden className="size-3.5" />
                )}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <Fields look={look} options={options} setLook={setLook} />
      <SaveStyle key={`${template?.id}-${isChanged}`} />
    </div>
  )
}

/** Two words in this style, roughly as in the picture. */
function Sample({ style }: { style: CaptionStyle }) {
  const isBox = style.highlight === 'box'
  return (
    <span
      aria-hidden
      className="flex h-14 items-center justify-center gap-1.5 bg-linear-to-br from-muted to-accent text-base"
      style={{
        fontFamily: `"${fontFamily(style.font)}"`,
        color: style.colour,
        textTransform: style.uppercase ? 'uppercase' : undefined,
        WebkitTextStroke: style.outline > 0 ? `3px ${style.outline_colour}` : undefined,
        paintOrder: 'stroke fill',
      }}
    >
      Say
      <span
        className="rounded-xs px-1"
        style={isBox ? { background: style.highlight_colour } : { color: style.highlight_colour }}
      >
        this
      </span>
    </span>
  )
}

const percent = (value: number) => `${(value * 100).toFixed(1)}%`

function Fields({
  look,
  options,
  setLook,
}: {
  look: CaptionStyle
  options: CaptionOptions
  setLook: (changes: Partial<CaptionStyle>, merge?: string) => void
}) {
  const { colours } = options
  return (
    <div className="space-y-5 border-t pt-6">
      <label className="grid gap-2 text-sm">
        <span>Font</span>
        <Select
          value={look.font}
          onChange={(event) => setLook({ font: event.target.value as CaptionStyle['font'] })}
        >
          {options.fonts.map(({ name, label }) => (
            <option key={name} value={name}>
              {label}
            </option>
          ))}
        </Select>
      </label>
      <Slider
        label="Size"
        shown={percent(look.size)}
        min={options.size.smallest}
        max={options.size.largest}
        step={0.001}
        value={look.size}
        onChange={(size) => setLook({ size }, 'size')}
      />
      <Slider
        label="Place, from top to bottom"
        shown={percent(look.position)}
        min={options.position.smallest}
        max={options.position.largest}
        step={0.005}
        value={look.position}
        onChange={(position) => setLook({ position }, 'position')}
      />
      <ColourField
        label="Text"
        colours={colours}
        value={look.colour}
        onChange={(colour) => setLook({ colour }, 'colour')}
      />
      {look.highlight !== 'none' && (
        <ColourField
          label="Spoken word"
          colours={colours}
          value={look.highlight_colour}
          onChange={(highlight_colour) => setLook({ highlight_colour }, 'highlight_colour')}
        />
      )}
      <CheckOption
        label="Another colour for important words"
        text="Numbers, and words from the headline."
        isOn={look.strong_colour !== null}
        onChange={(isOn) => setLook({ strong_colour: isOn ? look.highlight_colour : null })}
      />
      {look.strong_colour && (
        <ColourField
          label="Important words"
          colours={colours}
          value={look.strong_colour}
          onChange={(strong_colour) => setLook({ strong_colour }, 'strong_colour')}
        />
      )}
      <Slider
        label="Outline"
        shown={percent(look.outline)}
        min={options.outline.smallest}
        max={options.outline.largest}
        step={0.0005}
        value={look.outline}
        onChange={(outline) => setLook({ outline }, 'outline')}
      />
      {look.outline > 0 && (
        <ColourField
          label="Colour of the outline"
          colours={colours}
          value={look.outline_colour}
          onChange={(outline_colour) => setLook({ outline_colour }, 'outline_colour')}
        />
      )}
      <Slider
        label="Plate behind the words"
        shown={look.plate === 0 ? 'None' : `${Math.round(look.plate * 100)}%`}
        min={0}
        max={1}
        step={0.05}
        value={look.plate}
        onChange={(plate) => setLook({ plate }, 'plate')}
      />
      {look.plate > 0 && (
        <ColourField
          label="Colour of the plate"
          colours={colours}
          value={look.plate_colour}
          onChange={(plate_colour) => setLook({ plate_colour }, 'plate_colour')}
        />
      )}
      <CheckOption
        label="New lines appear softly"
        isOn={look.animated}
        onChange={(animated) => setLook({ animated })}
      />
    </div>
  )
}

/** Keeps the look for other clips. */
function SaveStyle() {
  const { look, template, isChanged, useTemplate: chooseTemplate } = useLook()
  const [name, setName] = useState('')
  const change = useChangeTemplates()
  if (!look || !template) return null
  const isMine = !template.is_built_in
  if (!isChanged && !isMine) return null
  return (
    <div className="space-y-3 border-t pt-6 text-sm">
      {isChanged && (
        <>
          <p className="text-muted-foreground">
            You changed the style “{template.name}” for this clip only.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => chooseTemplate(template.id)}>
              Undo all changes
            </Button>
            {isMine && (
              <Button
                size="sm"
                variant="outline"
                disabled={change.isPending}
                onClick={() =>
                  change.mutate(
                    { action: 'change', id: template.id, style: look },
                    { onSuccess: () => chooseTemplate(template.id) },
                  )
                }
              >
                Change “{template.name}”
              </Button>
            )}
          </div>
          <form
            className="flex gap-2"
            onSubmit={(event) => {
              event.preventDefault()
              change.mutate(
                { action: 'create', name: name.trim(), style: look },
                { onSuccess: (made) => made && chooseTemplate(made.id) },
              )
            }}
          >
            <Input
              aria-label="Name of the new style"
              placeholder="Name of a new style"
              maxLength={60}
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="h-8"
            />
            <Button type="submit" size="sm" disabled={!name.trim() || change.isPending}>
              <SaveIcon />
              Save
            </Button>
          </form>
        </>
      )}
      {isMine && !isChanged && (
        <ConfirmDialog
          title={`Delete the style “${template.name}”?`}
          text="Clips that use it go back to the style Bold. Finished files stay as they are."
          action="Delete style"
          onConfirm={() =>
            change.mutate(
              { action: 'delete', id: template.id },
              { onSuccess: () => chooseTemplate('bold') },
            )
          }
        >
          <Button size="sm" variant="ghost" disabled={change.isPending}>
            <Trash2Icon />
            Delete this style
          </Button>
        </ConfirmDialog>
      )}
      {change.error && <ErrorNotice error={change.error} />}
    </div>
  )
}
