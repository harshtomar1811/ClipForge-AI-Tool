import type { ReactNode } from 'react'

/** Something that can be switched on and off, with a line that explains it. */
export function CheckOption({
  label,
  text,
  isOn,
  onChange,
}: {
  label: ReactNode
  text?: ReactNode
  isOn: boolean
  onChange: (isOn: boolean) => void
}) {
  return (
    <label className="flex cursor-pointer gap-3 text-sm">
      <input
        type="checkbox"
        className="mt-0.5 size-4 shrink-0 accent-primary"
        checked={isOn}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="min-w-0 space-y-0.5">
        <span className="block font-medium wrap-anywhere">{label}</span>
        {text && <span className="block text-muted-foreground">{text}</span>}
      </span>
    </label>
  )
}
