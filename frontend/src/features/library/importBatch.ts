import type { QueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import type { endpoints as makeEndpoints } from '@/api/endpoints'
import { keys } from '@/api/keys'
import { useUi } from '@/state/ui'
import { errorMessage, type ImportOutcome } from './messages'

type Endpoints = ReturnType<typeof makeEndpoints>

/**
 * Import the chosen files one by one, starting each picture as it arrives (a video waits for its
 * own click). It lives outside the screen, so leaving the screen does not end it; `importRun` in
 * the UI store says how far it has got and carries Stop.
 */
export async function importBatch(
  paths: string[],
  {
    endpoints,
    queryClient,
    onFfmpegMissing,
  }: {
    endpoints: Endpoints
    queryClient: QueryClient
    onFfmpegMissing: () => void
  },
): Promise<ImportOutcome> {
  const outcome: ImportOutcome = {
    imported: 0,
    failed: [],
    skipped: 0,
    processingUnavailable: false,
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
        const added = await endpoints.importSource({ path, storage_mode: 'MANAGED' })
        outcome.imported += 1
        refresh() // the card appears now, not after the last file
        if (added.type === 'IMAGE' && !outcome.processingUnavailable && !stopping()) {
          try {
            await endpoints.processSource(added.id)
          } catch (error) {
            // Any other refusal leaves the picture as "not processed": Process all picks it up.
            if (error instanceof ApiError && error.code === 'PROCESSING_UNAVAILABLE') {
              outcome.processingUnavailable = true
            }
          }
          refresh()
        }
      } catch (error) {
        if (error instanceof ApiError && error.code === 'MEDIA_TOOLS_UNAVAILABLE') onFfmpegMissing()
        outcome.failed.push({ path, message: errorMessage(error) })
      }
      progress(index + 1)
    }
    // A picture requested just as Stop was pressed may have been queued after Stop ran.
    if (stopping()) await endpoints.stopBatch().catch(() => undefined)
  } finally {
    useUi.setState({ importRun: null })
    refresh()
  }
  return outcome
}
