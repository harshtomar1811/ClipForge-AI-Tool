import { MenuIcon } from 'lucide-react'
import { useState } from 'react'
import { Outlet, useMatch } from 'react-router'

import { Sidebar } from '@/app/Sidebar'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetTrigger } from '@/components/ui/sheet'
import { UploadProvider } from '@/features/new-project/UploadProvider'
import { cn } from '@/lib/utils'

/**
 * The frame around every page.
 *
 * Wide screens (1024 px and up) show the full sidebar, medium screens show icons,
 * and small screens (below 768 px) show a menu button.
 */
export function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  // The editor needs every pixel: only icons in the sidebar, and no margins.
  const isEditor = useMatch('/clips/:projectId/:clipId/edit') !== null

  return (
    <UploadProvider>
      <div className="flex min-h-dvh flex-col md:flex-row">
        <a
          href="#content"
          className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
        >
          Skip to content
        </a>

        <header className="sticky top-0 z-40 flex h-14 items-center justify-between border-b bg-sidebar px-4 md:hidden">
          <Logo />
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon">
                <MenuIcon />
                <span className="sr-only">Open menu</span>
              </Button>
            </SheetTrigger>
            <SheetContent title="Menu">
              <Sidebar onNavigate={() => setMenuOpen(false)} />
            </SheetContent>
          </Sheet>
        </header>

        <aside
          className={cn(
            'sticky top-0 hidden h-dvh w-16 shrink-0 border-r bg-sidebar md:block',
            !isEditor && 'lg:hidden',
          )}
        >
          <Sidebar compact />
        </aside>
        {!isEditor && (
          <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 border-r bg-sidebar lg:block">
            <Sidebar />
          </aside>
        )}

        <main id="content" className={cn('min-w-0 flex-1', !isEditor && 'p-4 sm:p-6 lg:p-8')}>
          <div className={isEditor ? undefined : 'mx-auto max-w-6xl'}>
            <Outlet />
          </div>
        </main>
      </div>
    </UploadProvider>
  )
}
