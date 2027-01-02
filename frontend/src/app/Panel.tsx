import { useContext, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router'
import { PanelPlace } from './panelPlace'

/** What a page shows in the teal panel: its title or number, and its main buttons. */
export function Panel({ children }: { children: ReactNode }) {
  const place = useContext(PanelPlace)
  return place ? createPortal(children, place) : null
}

/** The one large number of a page, and what it counts. */
export function BigNumber({ value, children }: { value: number; children: ReactNode }) {
  const shown = value.toLocaleString('en')
  return (
    <div>
      <p
        className={`leading-[0.9] font-semibold tracking-[-0.05em] tabular-nums ${shown.length > 3 ? 'text-[clamp(4rem,8vw,6.5rem)]' : 'text-[clamp(5.5rem,10vw,8rem)]'}`}
      >
        {shown}
      </p>
      <p className="mt-3 text-2xl leading-tight">{children}</p>
    </div>
  )
}

/** The way back from a page inside a page. */
export function PanelBack({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="self-start rounded-sm underline-offset-4 hover:underline">
      ← {children}
    </Link>
  )
}
