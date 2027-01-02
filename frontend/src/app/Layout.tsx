import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router'
import { keys } from '@/api/keys'
import { CameraOn } from '@/features/cameras/CameraOn'
import { PolicyNotice } from '@/features/PolicyNotice'
import { useUi } from '@/state/ui'
import { PanelPlace } from './panelPlace'
import { useBackend } from './useBackend'

const link = ({ isActive }: { isActive: boolean }) =>
  `border-b-2 py-1 outline-none focus-visible:rounded-sm focus-visible:ring-3 focus-visible:ring-white/60 ${
    isActive ? 'border-white font-semibold' : 'border-transparent hover:border-white/50'
  }`

export function Layout() {
  const eventsStatus = useUi((state) => state.eventsStatus)
  const { endpoints } = useBackend()
  const [place, setPlace] = useState<HTMLElement | null>(null)
  // The newest run says which policy the results on screen come from.
  const latest = useQuery({
    queryKey: keys.latestRun,
    queryFn: () => endpoints.listRuns(undefined, 1),
  })
  return (
    <div className="min-h-screen md:grid md:grid-cols-[clamp(18rem,31vw,26rem)_minmax(0,1fr)]">
      <header className="flex flex-col gap-4 bg-primary px-7 pt-5 pb-7 text-primary-foreground md:sticky md:top-0 md:h-screen md:overflow-y-auto md:[scrollbar-color:#ffffff66_transparent] md:[scrollbar-width:thin]">
        <nav className="flex flex-wrap gap-x-4 gap-y-0.5 text-[0.9375rem]" aria-label="Main">
          <NavLink to="/library" className={link}>
            Library
          </NavLink>
          <NavLink to="/faces-to-name" className={link}>
            Faces to name
          </NavLink>
          <NavLink to="/identities" className={link}>
            People
          </NavLink>
          <NavLink to="/search" className={link}>
            Search
          </NavLink>
          <NavLink to="/cameras" className={link}>
            Cameras
          </NavLink>
          <NavLink to="/setup" className={link}>
            Setup
          </NavLink>
        </nav>
        <CameraOn />
        <div ref={setPlace} className="flex flex-1 flex-col gap-5 pt-6" />
        {/* (said on the screen only when something is wrong) */}
        <span
          className={eventsStatus === 'open' ? 'sr-only' : 'text-sm'}
          role="status"
          aria-label="Live updates"
        >
          {eventsStatus === 'open' ? 'Live' : 'Reconnecting…'}
        </span>
      </header>
      <main className="flex min-w-0 flex-col gap-5 px-8 py-8">
        <PolicyNotice policy={latest.data?.items[0]?.policy} />
        <PanelPlace value={place}>
          <Outlet />
        </PanelPlace>
      </main>
    </div>
  )
}
