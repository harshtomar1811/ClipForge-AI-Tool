import { Link } from 'react-router'

import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <div className="flex flex-col items-start gap-4 py-16">
      <h1 className="text-2xl font-semibold">This page does not exist</h1>
      <p className="text-muted-foreground">The address may be old, or have a typing mistake.</p>
      <Button asChild>
        <Link to="/">Go to the start page</Link>
      </Button>
    </div>
  )
}
