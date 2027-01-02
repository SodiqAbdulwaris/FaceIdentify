import type { QueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import type { endpoints as makeEndpoints } from '@/api/endpoints'
import { keys } from '@/api/keys'
import { useUi, whileWorking } from '@/state/ui'
import { errorMessage, type ImportOutcome } from './messages'

type Endpoints = ReturnType<typeof makeEndpoints>

// Refused because the picture is already queued, running or done: nothing is left to retry.
const QUEUED_ALREADY = new Set(['SOURCE_BUSY', 'SOURCE_ALREADY_PROCESSED'])

/**
 * Import the chosen files one by one, starting each picture as it arrives (a video waits for its
 * own click). It lives outside the screen, so leaving the screen does not end it; `importRun` in
 * the UI store says how far it has got and carries Stop.
 */
async function run(
  paths: string[],
  { endpoints, queryClient }: { endpoints: Endpoints; queryClient: QueryClient },
  skipExisting: boolean,
): Promise<void> {
  const outcome: ImportOutcome = {
    imported: 0,
    videos: 0,
    failed: [],
    already: 0,
    skipped: 0,
    processingUnavailable: false,
    notStarted: 0,
    mediaToolsMissing: false,
  }
  const stopping = () => useUi.getState().importRun?.stopping === true
  const progress = (done: number) =>
    useUi.setState((ui) => ({
      importRun: { done, total: paths.length, stopping: ui.importRun?.stopping ?? false },
    }))
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: keys.sources }) // the new card, the counts
    void queryClient.invalidateQueries({ queryKey: keys.runs })
  }

  progress(0)
  try {
    for (const [index, path] of paths.entries()) {
      if (stopping()) {
        outcome.skipped = paths.length - index
        break
      }
      try {
        const added = await endpoints.importSource({
          path,
          storage_mode: 'MANAGED',
          skip_existing: skipExisting,
        })
        outcome.imported += 1
        if (added.type === 'VIDEO') outcome.videos += 1
        refresh() // the card appears now, not after the last file
        if (added.type === 'IMAGE' && !outcome.processingUnavailable && !stopping()) {
          try {
            await endpoints.processSource(added.id)
          } catch (error) {
            // Any other refusal leaves the picture "not processed": Process all picks it up.
            if (error instanceof ApiError && error.code === 'PROCESSING_UNAVAILABLE') {
              outcome.processingUnavailable = true
            } else if (!(error instanceof ApiError && QUEUED_ALREADY.has(error.code))) {
              outcome.notStarted += 1
            }
          }
          refresh()
        }
      } catch (error) {
        if (error instanceof ApiError && error.code === 'SOURCE_ALREADY_IMPORTED') {
          outcome.already += 1
        } else {
          if (error instanceof ApiError && error.code === 'MEDIA_TOOLS_UNAVAILABLE') {
            outcome.mediaToolsMissing = true
          }
          outcome.failed.push({ path, message: errorMessage(error) })
        }
      }
      progress(index + 1)
    }
    // A picture requested just as Stop was pressed may have been queued after Stop ran.
    if (stopping()) await endpoints.stopBatch().catch(() => undefined)
  } finally {
    // Left for the Library screen to show: it may not be on screen when the import ends.
    useUi.setState({ importRun: null, importResult: outcome })
    refresh()
  }
}

/** `skipExisting` leaves out the files the library (or its recycle bin) already has. */
export async function importBatch(
  paths: string[],
  deps: { endpoints: Endpoints; queryClient: QueryClient },
  skipExisting = false,
): Promise<void> {
  try {
    await whileWorking(() => run(paths, deps, skipExisting))
  } finally {
    // Once more, now that the work no longer counts as under way: this reading may be the idle one.
    void deps.queryClient.invalidateQueries({ queryKey: keys.sources })
  }
}
