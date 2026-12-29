import { CircleCheckIcon } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'

import { useAccounts, usePlatforms } from '@/api/social'
import { ErrorNotice } from '@/components/ErrorNotice'
import { PageHeader } from '@/components/PageHeader'
import { Skeleton } from '@/components/ui/skeleton'
import { PlatformCard } from '@/features/accounts/PlatformCard'

export function AccountsPage() {
  const platforms = usePlatforms()
  const accounts = useAccounts()
  const [query] = useSearchParams()
  const [goodbye, setGoodbye] = useState('')
  const connected = platforms.data?.find((entry) => entry.name === query.get('connected'))
  const error = platforms.error ?? accounts.error
  const message = goodbye || (connected ? `${connected.title} is connected.` : '')

  return (
    <div className="space-y-6">
      <PageHeader
        title="Connected accounts"
        description="You sign in on the page of each platform. ClipForge never sees your password."
      />
      {error && <ErrorNotice error={error} />}
      {message && (
        <output className="flex items-center gap-3 rounded-lg border border-success/30 bg-success/10 p-4 text-sm">
          <CircleCheckIcon aria-hidden className="size-4 shrink-0 text-success" />
          {message}
        </output>
      )}
      <div className="grid items-start gap-6 xl:grid-cols-3">
        {platforms.data && accounts.data
          ? platforms.data.map((platform) => (
              <PlatformCard
                key={platform.name}
                platform={platform}
                accounts={accounts.data.filter((entry) => entry.platform === platform.name)}
                onGoodbye={setGoodbye}
              />
            ))
          : !error &&
            Array.from({ length: 3 }, (_, index) => (
              <Skeleton key={index} className="h-60 rounded-xl" />
            ))}
      </div>
    </div>
  )
}
