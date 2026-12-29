import { ChevronLeftIcon, ChevronRightIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import type { Post } from '@/api/social'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { dayOf, NAMES, nameOf, STATUS, toLocalInput } from '@/features/posts/describe'
import { useNow } from '@/lib/useNow'
import { cn } from '@/lib/utils'

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

/** The days of a month in whole weeks, from Monday to Sunday. */
export function weeksOf(year: number, month: number) {
  const first = new Date(year, month, 1)
  const before = (first.getDay() + 6) % 7
  const days = new Date(year, month + 1, 0).getDate()
  const weeks = Math.ceil((before + days) / 7)
  return Array.from({ length: weeks }, (_, week) =>
    Array.from({ length: 7 }, (_, day) => new Date(year, month, 1 - before + week * 7 + day)),
  )
}

export function PostCalendar({ posts }: { posts: Post[] }) {
  const [shown, setShown] = useState(() => {
    const now = new Date()
    return { year: now.getFullYear(), month: now.getMonth() }
  })
  const move = (months: number) => {
    const date = new Date(shown.year, shown.month + months, 1)
    setShown({ year: date.getFullYear(), month: date.getMonth() })
  }
  const byDay = new Map<string, Post[]>()
  for (const post of posts) {
    const day = dayOf(post)
    if (day) byDay.set(day, [...(byDay.get(day) ?? []), post])
  }
  const today = toLocalInput(new Date(useNow(true, 60_000))).slice(0, 10)
  const title = new Date(shown.year, shown.month, 1).toLocaleDateString('en', {
    month: 'long',
    year: 'numeric',
  })
  return (
    <Card aria-label="Calendar" className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <CardTitle aria-live="polite">{title}</CardTitle>
        <div className="flex gap-2">
          <Button
            size="icon"
            variant="outline"
            aria-label="Previous month"
            onClick={() => move(-1)}
          >
            <ChevronLeftIcon />
          </Button>
          <Button size="icon" variant="outline" aria-label="Next month" onClick={() => move(1)}>
            <ChevronRightIcon />
          </Button>
        </div>
      </div>
      <table className="w-full table-fixed border-collapse text-xs">
        <caption className="sr-only">Posts in {title}</caption>
        <thead>
          <tr>
            {WEEKDAYS.map((name) => (
              <th key={name} scope="col" className="pb-2 font-medium text-muted-foreground">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeksOf(shown.year, shown.month).map((week) => (
            <tr key={week[0]!.toISOString()}>
              {week.map((date) => {
                const day = toLocalInput(date).slice(0, 10)
                const isOutside = date.getMonth() !== shown.month
                return (
                  <td
                    key={day}
                    className={cn(
                      'h-20 border p-1 align-top sm:h-24',
                      isOutside && 'text-muted-foreground opacity-60',
                    )}
                  >
                    <span
                      aria-current={day === today ? 'date' : undefined}
                      className={cn(
                        'mb-1 inline-grid size-6 place-items-center rounded-full tabular-nums',
                        day === today && 'bg-primary text-primary-foreground',
                      )}
                    >
                      {date.getDate()}
                    </span>
                    <ul className="space-y-1">
                      {byDay.get(day)?.map((post) => (
                        <CalendarPost key={post.id} post={post} />
                      ))}
                    </ul>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}

function CalendarPost({ post }: { post: Post }) {
  const time = new Date(post.published_at ?? post.due_at!).toLocaleTimeString(undefined, {
    timeStyle: 'short',
  })
  const text = `${time} ${NAMES[post.platform]}: ${nameOf(post)}`
  return (
    <li>
      <Link
        to={`/posts/${post.id}`}
        title={text}
        aria-label={`${text}, ${STATUS[post.status].label}`}
        className={cn(
          'block truncate rounded-sm px-1 py-0.5 tabular-nums',
          post.status === 'published'
            ? 'bg-success/10 text-success'
            : post.status === 'planned' || post.status === 'publishing'
              ? 'bg-accent text-accent-foreground'
              : 'bg-warning/10 text-warning',
        )}
      >
        {time}
        <span className="hidden sm:inline"> {NAMES[post.platform]}</span>
      </Link>
    </li>
  )
}
