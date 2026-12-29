import { ArrowLeftIcon, ScissorsIcon } from 'lucide-react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'

import { useRecentClips } from '@/api/editor'
import { useRender } from '@/api/exports'
import { useAccounts, usePlatforms, usePost } from '@/api/social'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { nameOf, STATUS } from '@/features/posts/describe'
import { PostForm } from '@/features/posts/PostForm'
import { PostState } from '@/features/posts/PostState'

function isJustSaved(state: unknown) {
  return typeof state === 'object' && state !== null && 'isJustSaved' in state
}

/** Writes a new post, changes a draft, or shows what became of a post. */
export function PostPage() {
  const { postId: address } = useParams()
  const postId = address === 'new' ? undefined : address
  const location = useLocation()
  const [query] = useSearchParams()
  const navigate = useNavigate()
  const post = usePost(postId)
  const platforms = usePlatforms()
  const accounts = useAccounts()
  // Clips of all projects, the newest first. Only those with a finished file can be posted.
  const clips = useRecentClips(50)
  // You can also come from an older export, which is not in this list.
  const wanted = useRender(postId ? null : query.get('render'))
  const error = post.error ?? platforms.error ?? accounts.error ?? clips.error
  const isReady =
    platforms.data && accounts.data && clips.data && !wanted.isLoading && (!postId || post.data)
  const renders = (clips.data ?? []).flatMap((clip) => (clip.render ? [clip.render] : []))
  const clicked = wanted.data
  if (clicked?.status === 'completed' && !renders.some(({ id }) => id === clicked.id)) {
    renders.unshift(clicked)
  }

  return (
    <div className="space-y-6">
      <Link
        to="/posts"
        className="inline-flex items-center gap-2 rounded-sm text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeftIcon aria-hidden className="size-4" />
        Scheduled posts
      </Link>
      <PageHeader title={post.data ? nameOf(post.data) : 'New post'}>
        {post.data && (
          <Badge variant={STATUS[post.data.status].look}>{STATUS[post.data.status].label}</Badge>
        )}
      </PageHeader>
      {error && <ErrorNotice error={error} />}
      {!isReady ? (
        !error && <Skeleton className="h-96 rounded-xl" />
      ) : post.data && !post.data.can_change ? (
        <PostState post={post.data} platforms={platforms.data} />
      ) : renders.length === 0 && !post.data ? (
        <EmptyState
          icon={ScissorsIcon}
          title="No finished clip yet"
          text="Export a clip first. Then you can plan a post with it."
        >
          <Button asChild variant="outline">
            <Link to="/clips">Open your clips</Link>
          </Button>
        </EmptyState>
      ) : (
        <PostForm
          // Another post begins with its own values. But a new one that was just saved keeps
          // its form, because you are still working in it.
          key={isJustSaved(location.state) ? 'new' : address}
          post={post.data}
          platforms={platforms.data}
          accounts={accounts.data}
          renders={renders}
          wanted={{
            render: query.get('render'),
            platform: query.get('platform'),
          }}
          onSaved={(saved) => {
            if (postId) return
            void navigate(`/posts/${saved.id}`, { replace: true, state: { isJustSaved: true } })
          }}
        />
      )}
    </div>
  )
}
