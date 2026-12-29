import { cn } from '@/lib/utils'

type Colour = { name: string; value: string }

/** A few good colours, and the colour picker of the browser for all others. */
export function ColourField({
  label,
  colours,
  value,
  onChange,
}: {
  label: string
  colours: Colour[]
  value: string
  onChange: (value: string) => void
}) {
  const isOther = !colours.some((colour) => colour.value === value)
  return (
    <fieldset className="space-y-2 text-sm">
      <legend className="mb-2">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {colours.map((colour) => (
          <button
            key={colour.value}
            type="button"
            title={colour.name}
            aria-label={`${label}: ${colour.name}`}
            aria-pressed={colour.value === value}
            onClick={() => onChange(colour.value)}
            style={{ background: colour.value }}
            className={cn(
              'size-7 cursor-pointer rounded-full border border-input',
              colour.value === value && 'ring-2 ring-ring ring-offset-2 ring-offset-card',
            )}
          />
        ))}
        <label
          title="Another colour"
          className={cn(
            'relative grid size-7 cursor-pointer place-items-center overflow-hidden rounded-full border border-dashed border-muted-foreground text-muted-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring',
            isOther && 'border-solid ring-2 ring-ring ring-offset-2 ring-offset-card',
          )}
          style={isOther ? { background: value } : undefined}
        >
          <span aria-hidden>{isOther ? '' : '+'}</span>
          <input
            type="color"
            aria-label={`${label}: another colour`}
            value={value.toLowerCase()}
            onChange={(event) => onChange(event.target.value.toUpperCase())}
            className="absolute inset-0 cursor-pointer opacity-0"
          />
        </label>
      </div>
    </fieldset>
  )
}
