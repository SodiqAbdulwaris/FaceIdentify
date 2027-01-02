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
  /**
   * Work this screen is asking for in several steps (an import, Process all): the queue can look
   * empty between two steps, so a reading taken while `working` is above 0, or across a new start
   * (`workSeq` changed), is not taken as "idle".
   */
  working: number
  workSeq: number
  eventsStatus: EventsStatus
  setEventsStatus: (status: EventsStatus) => void
  importRun: ImportRun | null
  /** Faces to name shows every group in a list, not one question at a time. */
  allGroups: boolean
}

export const useUi = create<UiState>((set) => ({
  eventsStatus: 'connecting',
  setEventsStatus: (eventsStatus) => set({ eventsStatus }),
  importRun: null,
  allGroups: false,
  importResult: null,
  idleSince: null,
  working: 0,
  workSeq: 0,
}))

/** Run `work` (several requests that together make a batch) so the queue is not read as idle. */
export async function whileWorking<T>(work: () => Promise<T>): Promise<T> {
  useUi.setState((ui) => ({ working: ui.working + 1, workSeq: ui.workSeq + 1 }))
  try {
    return await work()
  } finally {
    useUi.setState((ui) => ({ working: ui.working - 1 }))
  }
}
