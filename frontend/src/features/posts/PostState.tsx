import { DownloadIcon, ExternalLinkIcon, FileTextIcon } from 'lucide-react'
import { useId, useState } from 'react'

import { renderUrl } from '@/api/exports'
import { postTextUrl, useChangePost, type Platform, type PostDetail } from '@/api/social'
import { CopyButton } from '@/components/CopyButton'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { placeOf } from '@/features/posts/describe'
import { PostHistory } from '@/features/posts/PostHistory'
import { formatDate } from '@/lib/format'

/** A post that is approved: what happens with it, and what you can do. */
export function PostState({ post, platforms }: { post: PostDetail; platforms: Platform[] }) {
  const platform = platforms.find((entry) => entry.name === post.platform)!
  const change = useChangePost()
  const canTakeBack = post.status === 'planned' || post.status === 'your_turn'
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="space-y-6">
        <Card aria-label="State" className="space-y-5">
          <Summary post={post} platform={platform} />
          {change.error && <ErrorNotice error={change.error} />}
          {post.status === 'unclear' && (
            <div className="flex flex-wrap gap-3">
              <Button
                disabled={change.isPending}
                onClick={() =>
                  change.mutate({ type: 'finish', id: post.id, exists: true, link: '' })
                }
              >
                Yes, it is there
              </Button>
              <Button
                variant="outline"
                disabled={change.isPending}
                onClick={() =>
                  change.mutate({ type: 'finish', id: post.id, exists: false, link: '' })
                }
              >
                No, it is not there
              </Button>
            </div>
          )}
          {canTakeBack && (
            <Button
              variant="outline"
              disabled={change.isPending}
              onClick={() => change.mutate({ type: 'take-back', id: post.id })}
            >
              Take it back to change it
            </Button>
          )}
        </Card>
        {post.by_hand && canTakeBack && <UploadKit post={post} platform={platform} />}
        <Card aria-label="Content" className="space-y-4 text-sm">
          <CardTitle>Content</CardTitle>
          {post.title && <p className="font-medium wrap-anywhere">{post.title}</p>}
          <p className="wrap-anywhere whitespace-pre-wrap">{post.text || 'No text'}</p>
        </Card>
      </div>
      <aside className="space-y-6">
        {post.render && (
          <Card aria-label="Preview">
            <video
              controls
              playsInline
              preload="metadata"
              src={renderUrl(post.render.id)}
              aria-label={`The finished clip ${post.render.title}`}
              className="mx-auto aspect-9/16 max-h-[60dvh] rounded-lg bg-screen"
            >
              <track kind="captions" />
            </video>
          </Card>
        )}
        <PostHistory events={post.events} />
      </aside>
    </div>
  )
}

function Summary({ post, platform }: { post: PostDetail; platform: Platform }) {
  const place = placeOf(post)
  if (post.status === 'published') {
    return (
      <div className="space-y-2 text-sm">
        <CardTitle>Published</CardTitle>
        <p className="tabular-nums">
          {place}, {formatDate(post.published_at ?? post.created_at)}
        </p>
        {post.link ? (
          <a
            href={post.link}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 break-all text-primary-text underline"
          >
            {post.link}
            <ExternalLinkIcon aria-hidden className="size-4 shrink-0" />
          </a>
        ) : (
          !post.by_hand && (
            <p className="text-muted-foreground">
              {platform.title} gave no link. That is normal for posts that only you can see.
            </p>
          )
        )}
      </div>
    )
  }
  if (post.status === 'publishing') {
    const percent = Math.round((post.progress ?? 0) * 100)
    const isSent = percent === 100
    return (
      <output className="block space-y-3 text-sm">
        <CardTitle>On its way to {platform.title}</CardTitle>
        <Progress value={percent} aria-label="Progress of the upload" />
        <span className="block tabular-nums">
          {isSent
            ? `${platform.title} is working on the video. This can take some minutes.`
            : `${percent}% is uploaded.`}
        </span>
        {post.problem && (
          <span className="block text-warning">
            {post.problem}
            {post.next_at && ` ClipForge tries again at ${formatDate(post.next_at)}.`}
          </span>
        )}
      </output>
    )
  }
  if (post.status === 'unclear') {
    return (
      <div className="space-y-2 text-sm">
        <CardTitle>Please look on {platform.title}</CardTitle>
        <p>{post.problem}</p>
        <p className="text-muted-foreground">
          ClipForge does not send it again by itself, because then it could appear twice.
        </p>
      </div>
    )
  }
  return (
    <div className="space-y-2 text-sm">
      <CardTitle>{post.status === 'your_turn' ? 'It is time to upload' : 'Planned'}</CardTitle>
      <p className="tabular-nums">
        {place}
        {post.due_at && `, ${formatDate(post.due_at)}`}
      </p>
      {post.status === 'planned' && !post.by_hand && (
        <p className="text-muted-foreground">
          This computer must be on, and ClipForge must be running at this time. If not, ClipForge
          asks you what to do. It does not post late by itself.
        </p>
      )}
    </div>
  )
}

/** Everything for an upload by hand, in the order in which you need it. */
function UploadKit({ post, platform }: { post: PostDetail; platform: Platform }) {
  const change = useChangePost()
  const [link, setLink] = useState('')
  const linkId = useId()
  return (
    <Card aria-label="Upload it yourself" className="space-y-5 text-sm">
      <CardTitle>Upload it yourself</CardTitle>
      <ol className="list-decimal space-y-5 pl-5">
        <li className="space-y-2">
          <p>Save the video on your computer.</p>
          {post.render && (
            <Button asChild size="sm">
              <a href={renderUrl(post.render.id, { download: true })}>
                <DownloadIcon />
                Download the video
              </a>
            </Button>
          )}
        </li>
        <li className="space-y-2">
          <p>Open the page of {platform.title} and choose this file.</p>
          <Button asChild size="sm" variant="outline">
            <a href={platform.upload_page} target="_blank" rel="noreferrer">
              <ExternalLinkIcon />
              Open {platform.title}
            </a>
          </Button>
        </li>
        <li className="space-y-2">
          <p>Paste title and text.</p>
          <div className="flex flex-wrap gap-2">
            {post.title && <CopyButton text={post.title} label="Copy title" />}
            {post.text && <CopyButton text={post.text} label="Copy text" />}
            <Button asChild size="sm" variant="ghost">
              <a href={postTextUrl(post.id)}>
                <FileTextIcon />
                Save as a file
              </a>
            </Button>
          </div>
        </li>
        <li className="space-y-3">
          <label htmlFor={linkId} className="block">
            Paste the link of your post here, if you like.
          </label>
          <Input
            id={linkId}
            type="url"
            placeholder="https://"
            value={link}
            onChange={(event) => setLink(event.target.value)}
          />
          {change.error && <ErrorNotice error={change.error} />}
          <Button
            disabled={change.isPending}
            onClick={() => change.mutate({ type: 'finish', id: post.id, exists: true, link })}
          >
            I uploaded it
          </Button>
        </li>
      </ol>
    </Card>
  )
}
