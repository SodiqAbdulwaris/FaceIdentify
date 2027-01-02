import { createContext } from 'react'

/** Where the layout keeps a place for the page's part of the panel (null outside the layout). */
export const PanelPlace = createContext<HTMLElement | null>(null)
