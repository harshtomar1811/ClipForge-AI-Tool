import type { Platform, PlatformName, Post, PostStatus } from '@/api/social'
import type { BadgeVariant } from '@/components/ui/badge'

export const STATUS: Record<PostStatus, { label: string; look: BadgeVariant }> = {
  draft: { label: 'Draft', look: 'neutral' },
  planned: { label: 'Planned', look: 'info' },
  publishing: { label: 'On its way', look: 'info' },
  published: { label: 'Published', look: 'success' },
  your_turn: { label: 'Your turn', look: 'warning' },
  missed: { label: 'Missed', look: 'warning' },
  unclear: { label: 'Please look', look: 'warning' },
  failed: { label: 'Not published', look: 'error' },
}

export const NAMES: Record<PlatformName, string> = {
  youtube: 'YouTube',
  instagram: 'Instagram',
  tiktok: 'TikTok',
}

/** TikTok's own words, and what they mean. */
export const PRIVACY: Record<string, string> = {
  SELF_ONLY: 'Only me',
  MUTUAL_FOLLOW_FRIENDS: 'Friends',
  FOLLOWER_OF_CREATOR: 'Followers',
  PUBLIC_TO_EVERYONE: 'Everyone',
}

/** The zone of this computer, for example "Asia/Calcutta". */
export function ownTimeZone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone
}

/** The length of a text as the platform counts it. The backend has the last word. */
export function countLetters(platform: Platform, text: string) {
  if (platform.counts_bytes) return new TextEncoder().encode(text).length
  // TikTok counts like JavaScript. Instagram counts a picture sign as one letter.
  return platform.name === 'tiktok' ? text.length : [...text].length
}

const pad = (value: number) => String(value).padStart(2, '0')

/** The form that a field for date and time wants: "2026-12-30T20:00", on this clock. */
export function toLocalInput(date: Date) {
  const day = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  return `${day}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** Tomorrow at the next full hour, as a first idea. */
export function suggestTime(now = new Date()) {
  const date = new Date(now)
  date.setDate(date.getDate() + 1)
  date.setHours(date.getHours() + 1, 0, 0, 0)
  return toLocalInput(date)
}

/** The day of a post on this clock: "2026-12-30". */
export function dayOf(post: Post) {
  const moment = post.published_at ?? post.due_at
  return moment ? toLocalInput(new Date(moment)).slice(0, 10) : null
}

/** What a post is called in a list. */
export function nameOf(post: Post) {
  return post.title || post.text.split('\n')[0] || post.clip_title
}

export function placeOf(post: Post) {
  if (post.by_hand) return `${NAMES[post.platform]}, by you`
  return `${NAMES[post.platform]}, @${post.account_name}`
}
