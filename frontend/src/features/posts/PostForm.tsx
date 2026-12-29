import { useId, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { renderUrl, type Render } from '@/api/exports'
import {
  useChangePost,
  useDeletePost,
  type Account,
  type Platform,
  type PlatformName,
  type PostDetail,
  type PostOptions,
} from '@/api/social'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorNotice } from '@/components/ErrorNotice'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { countLetters, ownTimeZone, suggestTime, toLocalInput } from '@/features/posts/describe'
import { PlatformOptions } from '@/features/posts/PlatformOptions'
import { PostHistory } from '@/features/posts/PostHistory'
import { ReviewDialog } from '@/features/posts/ReviewDialog'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Everything that shares more than you expect is off until you switch it on. */
const FIRST_OPTIONS: PostOptions = {
  share_to_feed: true,
  cover_ms: 0,
  is_ai_generated: false,
  privacy: '',
  allow_comments: false,
  allow_duets: false,
  allow_stitches: false,
  promotes_own_brand: false,
  is_paid_partnership: false,
}

export function PostForm({
  post,
  platforms,
  accounts,
  renders,
  wanted,
  onSaved,
}: {
  post: PostDetail | undefined
  platforms: Platform[]
  accounts: Account[]
  renders: Render[]
  wanted: { render: string | null; platform: string | null }
  onSaved: (post: PostDetail) => void
}) {
  const navigate = useNavigate()
  const change = useChangePost()
  const remove = useDeletePost()
  const zone = ownTimeZone()
  const video = useRef<HTMLVideoElement>(null)
  const titleId = useId()
  const textId = useId()

  const [name, setName] = useState<PlatformName>(
    () =>
      post?.platform ??
      platforms.find((entry) => entry.name === wanted.platform)?.name ??
      platforms[0]!.name,
  )
  const platform = platforms.find((entry) => entry.name === name)!
  const own = accounts.filter((account) => account.platform === name)
  const [accountId, setAccountId] = useState(() => post?.account_id ?? null)
  // A connected account is what most people want. "By hand" is one click away.
  const [isByHand, setIsByHand] = useState(post?.by_hand ?? false)
  const account = isByHand ? null : (own.find((entry) => entry.id === accountId) ?? own[0] ?? null)

  const [renderId, setRenderId] = useState(
    () => post?.render?.id ?? renders.find((entry) => entry.id === wanted.render)?.id ?? '',
  )
  const choices =
    post?.render && !renders.some((entry) => entry.id === post.render!.id)
      ? [post.render, ...renders]
      : renders
  const render = choices.find((entry) => entry.id === renderId)
  const [title, setTitle] = useState(() => post?.title ?? render?.title ?? '')
  const [text, setText] = useState(post?.text ?? '')
  const [options, setOptions] = useState<PostOptions>({ ...FIRST_OPTIONS, ...post?.options })
  const [when, setWhen] = useState<'later' | 'now'>('later')
  const [time, setTime] = useState(() =>
    // The old time of a missed post is over, so begin with a new one.
    post?.due_at && new Date(post.due_at) > new Date()
      ? toLocalInput(new Date(post.due_at))
      : suggestTime(),
  )
  const [review, setReview] = useState<PostDetail | null>(null)

  const save = (after: (saved: PostDetail) => void) =>
    change.mutate(
      {
        type: 'save',
        id: post?.id,
        post: {
          platform: name,
          render_id: renderId,
          account_id: account?.id ?? null,
          title: platform.longest_title > 0 ? title : '',
          text,
          options,
        },
      },
      { onSuccess: after },
    )

  const letters = countLetters(platform, text)
  const isTooLong = letters > platform.longest_text
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <Card aria-label="The post" className="space-y-6">
        {post?.problem && (
          <div
            role="alert"
            className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm"
          >
            <p>{post.problem}</p>
            {post.trouble === 'reconnect' && (
              <p className="mt-1">
                <Link to="/accounts" className="text-primary-text underline">
                  Connect the account again
                </Link>
                , then approve the post once more.
              </p>
            )}
            {post.status === 'missed' && (
              <p className="mt-1">Nothing was published. Choose a new time, or post it now.</p>
            )}
          </div>
        )}
        {!post && (
          <div className="space-y-2">
            <p className="text-sm font-medium">Platform</p>
            <SegmentedControl
              label="Platform"
              value={name}
              options={platforms.map((entry) => ({ value: entry.name, label: entry.title }))}
              onChange={(next) => {
                setName(next)
                setAccountId(null)
                setIsByHand(false)
              }}
            />
          </div>
        )}
        {platform.can_connect ? (
          <label className="grid gap-2 text-sm">
            <span className="font-medium">Account</span>
            <Select
              value={account?.id ?? 'by-hand'}
              onChange={(event) => {
                setIsByHand(event.target.value === 'by-hand')
                setAccountId(event.target.value)
              }}
            >
              {own.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.display_name} (@{entry.name})
                </option>
              ))}
              <option value="by-hand">I upload it myself</option>
            </Select>
            {own.length === 0 && (
              <span className="text-muted-foreground">
                No account is connected.{' '}
                <Link to="/accounts" className="text-primary-text underline">
                  Connect {platform.title}
                </Link>
              </span>
            )}
          </label>
        ) : (
          <p className="rounded-lg bg-muted p-4 text-sm">
            You upload this post to {platform.title} yourself. ClipForge prepares everything and
            reminds you here at the planned time.
          </p>
        )}
        <label className="grid gap-2 text-sm">
          <span className="font-medium">Video</span>
          <Select value={renderId} onChange={(event) => setRenderId(event.target.value)}>
            <option value="" disabled>
              Choose a finished clip
            </option>
            {choices.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.title} ({entry.height === 3840 ? '4K' : 'Full HD'},{' '}
                {formatDuration(entry.duration_ms ?? 0)})
              </option>
            ))}
          </Select>
        </label>
        {platform.longest_title > 0 && (
          <div className="grid gap-2 text-sm">
            <label htmlFor={titleId} className="font-medium">
              Title
            </label>
            <Input
              id={titleId}
              value={title}
              maxLength={200}
              aria-describedby={`${titleId}-count`}
              onChange={(event) => setTitle(event.target.value)}
            />
            <Count id={`${titleId}-count`} count={title.length} most={platform.longest_title} />
          </div>
        )}
        <div className="grid gap-2 text-sm">
          <label htmlFor={textId} className="font-medium">
            {platform.longest_title > 0 ? 'Description' : 'Text'}
          </label>
          <textarea
            id={textId}
            rows={6}
            maxLength={10_000}
            value={text}
            aria-describedby={`${textId}-count`}
            aria-invalid={isTooLong}
            onChange={(event) => setText(event.target.value)}
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
          />
          <Count
            id={`${textId}-count`}
            count={letters}
            most={platform.longest_text}
            note={
              platform.most_tags !== null ? `At most ${platform.most_tags} hashtags.` : undefined
            }
          />
        </div>
        {account && (
          <PlatformOptions
            platform={platform}
            account={account}
            options={options}
            lengthMs={render?.duration_ms ?? 0}
            onChange={(changes) => {
              setOptions((old) => ({ ...old, ...changes }))
              if (changes.cover_ms !== undefined && video.current) {
                // The preview shows the picture that you are choosing.
                video.current.pause()
                video.current.currentTime = changes.cover_ms / 1000
              }
            }}
          />
        )}
        <fieldset className="space-y-3">
          <legend className="mb-2 text-sm font-medium">When</legend>
          <SegmentedControl
            label="When"
            value={when}
            options={[
              { value: 'later', label: 'At a time' },
              { value: 'now', label: 'Now' },
            ]}
            onChange={setWhen}
          />
          {when === 'later' && (
            <label className="grid max-w-xs gap-2 text-sm">
              <span>Date and time</span>
              <Input
                type="datetime-local"
                value={time}
                onChange={(event) => setTime(event.target.value)}
              />
              <span className="text-muted-foreground">On your clock: {zone}</span>
            </label>
          )}
        </fieldset>
        {change.error && !review && <ErrorNotice error={change.error} />}
        {remove.error && <ErrorNotice error={remove.error} />}
        <div className="flex flex-wrap gap-3 border-t pt-6">
          <Button
            disabled={!renderId || change.isPending || (when === 'later' && !time)}
            onClick={() => save(setReview)}
          >
            Look at it and approve
          </Button>
          <Button
            variant="outline"
            disabled={!renderId || change.isPending}
            onClick={() => save(onSaved)}
          >
            Save as a draft
          </Button>
          {post && (
            <ConfirmDialog
              title="Delete this post?"
              text="Title and text are deleted. The video stays."
              action="Delete post"
              onConfirm={() => remove.mutate(post.id, { onSuccess: () => void navigate('/posts') })}
            >
              <Button variant="ghost">Delete</Button>
            </ConfirmDialog>
          )}
        </div>
      </Card>
      <aside className="space-y-6">
        <Card aria-label="Preview" className="space-y-4">
          <CardTitle>Your video</CardTitle>
          {render ? (
            <video
              ref={video}
              key={render.id}
              controls
              playsInline
              preload="metadata"
              src={renderUrl(render.id)}
              aria-label={`The finished clip ${render.title}`}
              className="mx-auto aspect-9/16 max-h-[60dvh] rounded-lg bg-screen"
            >
              <track kind="captions" />
            </video>
          ) : (
            <p className="text-sm text-muted-foreground">Choose a finished clip.</p>
          )}
        </Card>
        {post && post.events.length > 0 && <PostHistory events={post.events} />}
      </aside>
      {review && (
        <ReviewDialog
          post={review}
          platform={platform}
          localTime={when === 'later' ? time : null}
          zone={zone}
          onClose={() => {
            // The draft is saved, so its own page is the right place now.
            setReview(null)
            onSaved(review)
          }}
          onApproved={(approved) => void navigate(`/posts/${approved.id}`, { replace: true })}
        />
      )}
    </div>
  )
}

function Count({
  id,
  count,
  most,
  note,
}: {
  id: string
  count: number
  most: number
  note?: string
}) {
  return (
    <span
      id={id}
      className={cn('tabular-nums', count > most ? 'text-destructive' : 'text-muted-foreground')}
    >
      {count.toLocaleString('en')} of {most.toLocaleString('en')} {note}
    </span>
  )
}
