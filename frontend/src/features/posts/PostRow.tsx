import { Link } from 'react-router'

import type { Post } from '@/api/social'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import { nameOf, placeOf, STATUS } from '@/features/posts/describe'
import { formatDate } from '@/lib/format'

export function PostRow({ post }: { post: Post }) {
  const { label, look } = STATUS[post.status]
  const moment = post.published_at ?? post.due_at
  return (
    <li>
      <Link
        to={`/posts/${post.id}`}
        className="flex items-center gap-4 rounded-lg border border-input p-3 text-sm transition-colors hover:bg-muted"
      >
        <span className="block w-12 shrink-0 overflow-hidden rounded-md bg-muted">
          {post.picture ? (
            <img src={post.picture} alt="" className="aspect-9/16 w-full object-cover" />
          ) : (
            <span className="block aspect-9/16" />
          )}
        </span>
        <span className="min-w-0 flex-1 space-y-1">
          <span className="line-clamp-2 block font-medium wrap-anywhere">{nameOf(post)}</span>
          <span className="block wrap-anywhere text-muted-foreground tabular-nums">
            {placeOf(post)}
            {moment && `, ${formatDate(moment)}`}
          </span>
          {post.problem && <span className="block wrap-anywhere">{post.problem}</span>}
          {post.status === 'publishing' && post.progress !== null && (
            <Progress
              value={Math.round(post.progress * 100)}
              aria-label={`Upload of ${nameOf(post)}`}
              className="h-1.5"
            />
          )}
        </span>
        <Badge variant={look}>{label}</Badge>
      </Link>
    </li>
  )
}
