import type { PostDetail } from '@/api/social'
import { Card, CardTitle } from '@/components/ui/card'
import { formatDate } from '@/lib/format'
import { cn } from '@/lib/utils'

/** What happened to a post, with the platform's own number for its support. */
export function PostHistory({ events }: { events: PostDetail['events'] }) {
  return (
    <Card aria-label="History" className="space-y-4">
      <CardTitle>History</CardTitle>
      <ol className="space-y-3 text-sm">
        {events.map((event) => (
          <li
            key={`${event.at}-${event.text}`}
            className={cn('border-l-2 pl-3', event.is_problem ? 'border-warning' : 'border-input')}
          >
            <p className="wrap-anywhere">{event.text}</p>
            <p className="text-xs break-all text-muted-foreground tabular-nums">
              {formatDate(event.at)}
              {event.code && `, code ${event.code}`}
              {event.log_id && `, number ${event.log_id}`}
            </p>
          </li>
        ))}
      </ol>
    </Card>
  )
}
