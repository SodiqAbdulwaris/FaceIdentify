// Client-only UI state (decision 5): nothing here is server data, which lives in the query cache.

import { create } from 'zustand'
import type { EventsStatus } from '@/api/events'
import type { ImportOutcome } from '@/features/library/messages'

/** An import under way. It is here, not in the screen, because it goes on when the screen is left. */
export interface ImportRun {
  done: number
  total: number
  /** Stop was pressed: no further file is imported or started. */
  stopping: boolean
}

interface UiState {
  /** What the latest import ended with, until a Library screen has shown it. */
  importResult: ImportOutcome | null
  /**
   * The server's time when the library was last seen with nothing queued or running (and nothing
   * being imported): what a batch is counted from. Null until seen, e.g. after a restart.
   */
  idleSince: string | null
  eventsStatus: EventsStatus
  setEventsStatus: (status: EventsStatus) => void
  importRun: ImportRun | null
}

export const useUi = create<UiState>((set) => ({
  eventsStatus: 'connecting',
  setEventsStatus: (eventsStatus) => set({ eventsStatus }),
  importRun: null,
  importResult: null,
  idleSince: null,
}))
