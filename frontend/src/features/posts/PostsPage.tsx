import { CalendarClockIcon, PlusIcon } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { needsYou, usePosts, type Post } from '@/api/social'
import { EmptyState } from '@/components/EmptyState'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { SegmentedControl } from '@/components/SegmentedControl'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { PostCalendar } from '@/features/posts/PostCalendar'
import { PostRow } from '@/features/posts/PostRow'

type View = 'list' | 'calendar'

export function PostsPage() {
  const posts = usePosts()
  const [query, setQuery] = useSearchParams()
  const view: View = query.get('view') === 'calendar' ? 'calendar' : 'list'
  const all = posts.data ?? []
  const waiting = all.filter(needsYou)
  return (
    <div className="space-y-6">
      <PageHeader
        title="Scheduled posts"
        description="Nothing is published without your approval. ClipForge must be running at the planned time."
      >
        {all.length > 0 && (
          <SegmentedControl
            label="View"
            value={view}
            options={[
              { value: 'list', label: 'List' },
              { value: 'calendar', label: 'Calendar' },
            ]}
            onChange={(next: View) =>
              setQuery(next === 'calendar' ? { view: next } : {}, { replace: true })
            }
          />
        )}
        <Button asChild>
          <Link to="/posts/new">
            <PlusIcon />
            New post
          </Link>
        </Button>
      </PageHeader>
      {posts.error && <ErrorNotice error={posts.error} />}
      {posts.isPending && <Skeleton className="h-60 rounded-xl" />}
      {posts.data?.length === 0 && (
        <EmptyState
          icon={CalendarClockIcon}
          title="No posts yet"
          text="Choose a finished clip, write a text, and decide when it should appear."
        >
          <Button asChild variant="outline">
            <Link to="/posts/new">Write the first post</Link>
          </Button>
        </EmptyState>
      )}
      <Group title="Waits for you" posts={waiting} />
      {view === 'calendar' && all.length > 0 ? (
        <PostCalendar posts={all} />
      ) : (
        <>
          <Group
            title="Planned"
            posts={all.filter((post) => ['planned', 'publishing'].includes(post.status))}
          />
          <Group title="Drafts" posts={all.filter((post) => post.status === 'draft')} />
          <Group
            title="Published"
            posts={all
              .filter((post) => post.status === 'published')
              .toSorted((a, b) => (b.published_at ?? '').localeCompare(a.published_at ?? ''))}
          />
        </>
      )}
    </div>
  )
}

function Group({ title, posts }: { title: string; posts: Post[] }) {
  if (posts.length === 0) return null
  return (
    <Card aria-label={title} className="space-y-4">
      <CardTitle>
        {title} <span className="font-normal text-muted-foreground">{posts.length}</span>
      </CardTitle>
      <ul className="space-y-3">
        {posts.map((post) => (
          <PostRow key={post.id} post={post} />
        ))}
      </ul>
    </Card>
  )
}
