import { BadgeCheckIcon, CircleCheckIcon, TriangleAlertIcon, UploadIcon } from 'lucide-react'
import { useState } from 'react'

import {
  useAccountState,
  useConnect,
  useDisconnect,
  type Account,
  type Platform,
} from '@/api/social'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { CopyButton } from '@/components/CopyButton'
import { ErrorNotice } from '@/components/ErrorNotice'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardTitle } from '@/components/ui/card'
import { formatDate } from '@/lib/format'

/** Where you can remove an app yourself. */
const PERMISSION_PAGES: Record<string, string> = {
  instagram: 'Facebook, Settings, Business integrations',
  tiktok: 'TikTok, Settings, Security and permissions, Apps',
}

export function PlatformCard({
  platform,
  accounts,
  onGoodbye,
}: {
  platform: Platform
  accounts: Account[]
  onGoodbye: (message: string) => void
}) {
  const connect = useConnect()
  // Not in the row of the account: the row disappears before the answer can be shown.
  const disconnect = useDisconnect()
  const leave = (account: Account) =>
    disconnect.mutate(account.id, {
      onSuccess: ({ is_revoked }) =>
        onGoodbye(
          is_revoked
            ? `@${account.name} is disconnected, and ${platform.title} confirmed it.`
            : `@${account.name} is disconnected, and the keys are deleted here. ${platform.title} did not confirm it, so also remove your app there: ${PERMISSION_PAGES[platform.name] ?? platform.title}.`,
        ),
    })
  return (
    <Card aria-label={platform.title} className="space-y-5">
      <CardTitle>{platform.title}</CardTitle>
      {!platform.can_connect ? (
        <ByHand />
      ) : platform.missing.length > 0 ? (
        <Missing platform={platform} />
      ) : (
        <>
          {accounts.length === 0 && (
            <p className="text-sm text-muted-foreground">No account is connected.</p>
          )}
          <ul className="space-y-4">
            {accounts.map((account) => (
              <AccountRow
                key={account.id}
                account={account}
                platform={platform}
                isBusy={disconnect.isPending}
                onDisconnect={() => leave(account)}
              />
            ))}
          </ul>
          {connect.error && <ErrorNotice error={connect.error} />}
          {disconnect.error && <ErrorNotice error={disconnect.error} />}
          <Button
            variant={accounts.length > 0 ? 'outline' : 'default'}
            disabled={connect.isPending || connect.isSuccess}
            onClick={() => connect.mutate(platform.name)}
          >
            {accounts.some((account) => account.problem)
              ? 'Connect again'
              : accounts.length > 0
                ? 'Connect another account'
                : `Connect ${platform.title}`}
          </Button>
        </>
      )}
      {platform.is_limited && (
        <p className="border-t pt-4 text-sm text-muted-foreground">
          TikTok has not checked your app. Until then, your posts can be seen only by you, and your
          TikTok account must be private while ClipForge posts.
        </p>
      )}
    </Card>
  )
}

function ByHand() {
  return (
    <div className="space-y-3 text-sm text-muted-foreground">
      <p className="flex items-start gap-2 text-foreground">
        <UploadIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-primary-text" />
        You upload these posts yourself.
      </p>
      <p>
        ClipForge prepares the file, the title and the text. At the planned time, the post waits for
        you under Scheduled posts.
      </p>
      <p>
        Why: ClipForge can fetch videos from pasted YouTube links. YouTube does not allow such an
        app to upload through its interface as well.
      </p>
    </div>
  )
}

function Missing({ platform }: { platform: Platform }) {
  return (
    <div className="space-y-3 text-sm">
      <p>
        {platform.title} wants you to have a small app of your own there. It is free. Then write
        these lines into the file <code className="rounded-sm bg-muted px-1">.env</code> and start
        ClipForge again:
      </p>
      <ul className="space-y-1 rounded-lg bg-muted p-3 font-mono text-xs break-all">
        {platform.missing.map((name) => (
          <li key={name}>{name}=</li>
        ))}
      </ul>
      <p>{platform.title} also asks for an address for redirects. Use exactly this one:</p>
      <p className="rounded-lg bg-muted p-3 font-mono text-xs break-all">{platform.redirect}</p>
      <CopyButton text={platform.redirect} label="Copy the address" />
      <p className="text-muted-foreground">The guide of Task 8 shows each step.</p>
    </div>
  )
}

function AccountRow({
  account,
  platform,
  isBusy,
  onDisconnect,
}: {
  account: Account
  platform: Platform
  isBusy: boolean
  onDisconnect: () => void
}) {
  const [isAsked, setIsAsked] = useState(false)
  const state = useAccountState(isAsked ? account.id : null)
  const planned =
    account.planned_posts > 0
      ? ` ${account.planned_posts === 1 ? 'One planned post becomes a draft' : `${account.planned_posts} planned posts become drafts`}.`
      : ''
  return (
    <li className="space-y-3 rounded-lg border border-input p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium wrap-anywhere">{account.display_name}</p>
          <p className="wrap-anywhere text-muted-foreground">@{account.name}</p>
        </div>
        {account.problem ? (
          <Badge variant="error">
            <TriangleAlertIcon />
            Connect again
          </Badge>
        ) : (
          <Badge variant="success">
            <CircleCheckIcon />
            Connected
          </Badge>
        )}
      </div>
      {account.problem && <p>{account.problem}</p>}
      <p className="flex items-start gap-2 text-muted-foreground">
        {account.verified_at ? (
          <>
            <BadgeCheckIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-success" />
            Proven: a real post from ClipForge appeared on {formatDate(account.verified_at)}.
          </>
        ) : (
          'Not proven yet: no real post from ClipForge has appeared here.'
        )}
      </p>
      {state.error && <ErrorNotice error={state.error} />}
      {state.data && (
        <output className="block">
          {platform.title} answers, and posting is allowed.
          {state.data.limit !== null &&
            ` Used: ${state.data.used ?? 0} of ${state.data.limit} posts in 24 hours.`}
          {state.data.longest_ms !== null &&
            ` Longest video: ${Math.round(state.data.longest_ms / 60_000)} minutes.`}
        </output>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="outline"
          disabled={state.isFetching}
          onClick={() => (isAsked ? void state.refetch() : setIsAsked(true))}
        >
          {state.isFetching ? 'Asking' : 'Check'}
        </Button>
        <ConfirmDialog
          title={`Disconnect @${account.name}?`}
          text={`ClipForge gives the permission back and deletes the keys.${planned} Published posts stay on ${platform.title}.`}
          action="Disconnect"
          onConfirm={onDisconnect}
        >
          <Button size="sm" variant="ghost" disabled={isBusy}>
            Disconnect
          </Button>
        </ConfirmDialog>
      </div>
    </li>
  )
}
