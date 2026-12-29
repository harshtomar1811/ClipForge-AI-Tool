import { useId } from 'react'

import { useAccountState, type Account, type Platform, type PostOptions } from '@/api/social'
import { CheckOption } from '@/components/CheckOption'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Select } from '@/components/ui/input'
import { Slider } from '@/components/ui/slider'
import { PRIVACY } from '@/features/posts/describe'
import { formatMoment } from '@/lib/format'

type Props = {
  platform: Platform
  account: Account
  options: PostOptions
  lengthMs: number
  onChange: (changes: Partial<PostOptions>) => void
}

/** What only this platform offers. */
export function PlatformOptions(props: Props) {
  const { platform, options, lengthMs, onChange } = props
  return (
    <div className="space-y-5">
      {platform.name === 'instagram' && (
        <CheckOption
          label="Also show it in the feed"
          text="Otherwise it appears only under Reels."
          isOn={options.share_to_feed}
          onChange={(share_to_feed) => onChange({ share_to_feed })}
        />
      )}
      {platform.name === 'tiktok' && <TikTokOptions {...props} />}
      <Slider
        label="Picture for the cover"
        shown={formatMoment(options.cover_ms)}
        min={0}
        max={Math.max(0, lengthMs - 100)}
        step={100}
        value={Math.min(options.cover_ms, Math.max(0, lengthMs - 100))}
        onChange={(cover_ms) => onChange({ cover_ms })}
      />
      <CheckOption
        label="Made with AI"
        text={`${platform.title} then shows a note. Switch this on if voices, faces or scenes were made by AI. Cutting and captions do not count.`}
        isOn={options.is_ai_generated}
        onChange={(is_ai_generated) => onChange({ is_ai_generated })}
      />
    </div>
  )
}

/** TikTok prescribes this form: who, what is allowed, and advertising. Nothing is chosen for you. */
function TikTokOptions({ platform, account, options, onChange }: Props) {
  const state = useAccountState(account.id)
  const privacyId = useId()
  if (state.error) return <ErrorNotice error={state.error} />
  if (!state.data) {
    return <p className="text-sm text-muted-foreground">Asking TikTok what is allowed.</p>
  }
  const { privacy_options, comments_off, duets_off, stitches_off } = state.data
  const isAdvertising = options.promotes_own_brand || options.is_paid_partnership
  return (
    <>
      <p className="text-sm">
        This post goes to <strong>{account.display_name}</strong>.
      </p>
      <div className="grid gap-2 text-sm">
        <label htmlFor={privacyId} className="font-medium">
          Who can see it
        </label>
        <Select
          id={privacyId}
          value={privacy_options.includes(options.privacy) ? options.privacy : ''}
          onChange={(event) => onChange({ privacy: event.target.value })}
        >
          <option value="" disabled>
            Please choose
          </option>
          {privacy_options.map((name) => (
            <option
              key={name}
              value={name}
              disabled={name === 'SELF_ONLY' && options.is_paid_partnership}
            >
              {PRIVACY[name] ?? name}
            </option>
          ))}
        </Select>
        {platform.is_limited && (
          <span className="text-muted-foreground">
            TikTok has not checked your app, so only you can see the post. In TikTok you can change
            this later for each video.
          </span>
        )}
      </div>
      <fieldset className="space-y-3">
        <legend className="mb-2 text-sm font-medium">Allow others to</legend>
        {(
          [
            ['Comment', 'allow_comments', comments_off],
            ['Duet', 'allow_duets', duets_off],
            ['Stitch', 'allow_stitches', stitches_off],
          ] as const
        ).map(([label, name, isOff]) => (
          <label key={name} className="flex items-center gap-3 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-primary"
              disabled={isOff}
              checked={options[name] && !isOff}
              onChange={(event) => onChange({ [name]: event.target.checked })}
            />
            <span className={isOff ? 'text-muted-foreground' : undefined}>
              {label}
              {isOff && ' (off in your TikTok settings)'}
            </span>
          </label>
        ))}
      </fieldset>
      <fieldset className="space-y-3">
        <legend className="mb-2 text-sm font-medium">Does this video promote something?</legend>
        <CheckOption
          label="Your brand"
          text="You promote yourself or your own business."
          isOn={options.promotes_own_brand}
          onChange={(promotes_own_brand) => onChange({ promotes_own_brand })}
        />
        {platform.is_limited ? (
          <p className="text-sm text-muted-foreground">
            Paid partnerships cannot be posted from here, because TikTok does not allow them for
            posts that only you can see.
          </p>
        ) : (
          <CheckOption
            label="Branded content"
            text="Another brand pays you for this video."
            isOn={options.is_paid_partnership}
            onChange={(is_paid_partnership) =>
              onChange({
                is_paid_partnership,
                ...(is_paid_partnership && options.privacy === 'SELF_ONLY' ? { privacy: '' } : {}),
              })
            }
          />
        )}
        {isAdvertising && (
          <p className="text-sm text-muted-foreground">
            TikTok will label your video as{' '}
            {options.is_paid_partnership ? '"Paid partnership"' : '"Promotional content"'}.
          </p>
        )}
      </fieldset>
    </>
  )
}
