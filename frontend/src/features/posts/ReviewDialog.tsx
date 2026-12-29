import { useState } from 'react'

import { useChangePost, type Platform, type PostDetail } from '@/api/social'
import { CheckOption } from '@/components/CheckOption'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { PRIVACY } from '@/features/posts/describe'
import { formatDate, formatDuration } from '@/lib/format'

const MUSIC = 'https://www.tiktok.com/legal/page/global/music-usage-confirmation/en'
const BRANDED = 'https://www.tiktok.com/legal/page/global/bc-policy/en'

/**
 * The last look. It shows what the backend has saved, and not what stands in the form.
 * `post.content` stands for exactly this, and your approval counts for nothing else.
 */
export function ReviewDialog({
  post,
  platform,
  localTime,
  zone,
  onClose,
  onApproved,
}: {
  post: PostDetail
  platform: Platform
  localTime: string | null
  zone: string
  onClose: () => void
  onApproved: (post: PostDetail) => void
}) {
  const approve = useChangePost()
  const [hasRights, setHasRights] = useState(false)
  const canApprove = post.problems.length === 0 && (!post.needs_rights || hasRights)
  const moment = localTime ? formatDate(localTime) : 'Now'
  const facts: [string, string][] = [
    [
      'Where',
      post.by_hand
        ? `${platform.title}, uploaded by you`
        : `${platform.title}, @${post.account_name}`,
    ],
    ['When', localTime ? `${moment} (${zone})` : moment],
    [
      'Video',
      post.render
        ? `${post.render.title}, ${post.render.height === 3840 ? '4K' : 'Full HD'}, ${formatDuration(post.render.duration_ms ?? 0)}`
        : 'Missing',
    ],
    ...(post.title ? [['Title', post.title] as [string, string]] : []),
    ['Text', post.text || 'No text'],
    ...(post.platform === 'tiktok' && !post.by_hand
      ? [
          ['Who can see it', PRIVACY[post.options.privacy ?? ''] ?? 'Not chosen'] as [
            string,
            string,
          ],
        ]
      : []),
  ]
  return (
    <Dialog open onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent
        title="Is everything right?"
        description={
          post.by_hand
            ? 'ClipForge sends nothing. At this time, the post waits for you.'
            : `After your approval, ClipForge publishes this on ${platform.title}.`
        }
      >
        <dl className="grid gap-3 text-sm sm:grid-cols-[8rem_minmax(0,1fr)]">
          {facts.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted-foreground">{name}</dt>
              <dd className="max-h-40 overflow-y-auto wrap-anywhere whitespace-pre-wrap">
                {value}
              </dd>
            </div>
          ))}
        </dl>
        {post.problems.length > 0 && (
          <div
            role="alert"
            className="space-y-2 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm"
          >
            <p className="font-medium">This has to change first:</p>
            <ul className="list-disc space-y-1 pl-5">
              {post.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </div>
        )}
        {post.warnings.map((warning) => (
          <p
            key={warning}
            className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm"
          >
            {warning}
          </p>
        ))}
        {post.needs_rights && (
          <CheckOption
            label="I own this video, or I have permission to post it"
            text={`It came from a link. Posting the work of others without permission can cost you your ${platform.title} account.`}
            isOn={hasRights}
            onChange={setHasRights}
          />
        )}
        {post.platform === 'tiktok' && !post.by_hand && (
          <p className="text-sm text-muted-foreground">
            By posting, you agree to TikTok's{' '}
            {post.options.is_paid_partnership && (
              <>
                <OutLink address={BRANDED}>Branded Content Policy</OutLink> and{' '}
              </>
            )}
            <OutLink address={MUSIC}>Music Usage Confirmation</OutLink>. It can take a few minutes
            until the video appears on your profile.
          </p>
        )}
        {approve.error && <ErrorNotice error={approve.error} />}
        <div className="flex flex-wrap justify-end gap-3">
          <Button variant="outline" onClick={onClose}>
            Change something
          </Button>
          <Button
            disabled={!canApprove || approve.isPending}
            onClick={() =>
              approve.mutate(
                {
                  type: 'approve',
                  id: post.id,
                  approval: {
                    content: post.content,
                    local_time: localTime,
                    time_zone: zone,
                    rights_confirmed: hasRights,
                  },
                },
                { onSuccess: onApproved },
              )
            }
          >
            {post.by_hand ? 'Plan it' : localTime ? 'Approve and plan' : 'Approve and post now'}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

function OutLink({ address, children }: { address: string; children: string }) {
  return (
    <a href={address} target="_blank" rel="noreferrer" className="text-primary-text underline">
      {children}
    </a>
  )
}
