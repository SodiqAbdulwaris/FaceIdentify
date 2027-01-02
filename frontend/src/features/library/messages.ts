import { ApiError } from '@/api/client'
import type { BatchCounts } from '@/api/types'

/** What to tell a person about a failed request: the API's own message, never a stack or an id. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong.'
}

export interface ImportOutcome {
  /** Every file imported, the videos among them included. */
  imported: number
  videos: number
  failed: { path: string; message: string }[]
  /** Files of a folder that the library already had. */
  already: number
  /** Files left alone because Stop was pressed. */
  skipped: number
  /** The pictures were imported but processing could not be started for them. */
  processingUnavailable: boolean
  /** Pictures imported whose processing was refused for another reason (Process all retries). */
  notStarted: number
  /** A video could not be imported because the media tools are not there. */
  mediaToolsMissing: boolean
}

export const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

export function importSummary({
  imported,
  videos,
  failed,
  already,
  skipped,
  processingUnavailable,
  notStarted,
}: ImportOutcome): string {
  const images = imported - videos
  const what = [
    images > 0 || videos === 0 ? counted(images, 'image', 'images') : '',
    videos > 0 ? counted(videos, 'video', 'videos') : '',
  ].filter(Boolean)
  const parts = [`Imported ${what.join(' and ')}.`]
  if (videos > 0) {
    parts.push(
      `Videos do not start by themselves: press Process on ${videos === 1 ? 'the video' : 'a video'} to find the faces in it.`,
    )
  }
  if (already > 0) {
    const [was, it] = already === 1 ? ['was', 'it'] : ['were', 'them']
    parts.push(
      `${already} ${was} left out: your library or its recycle bin already has ${it}.`,
    )
  }
  if (failed.length > 0) {
    const first = failed[0]
    const name = first.path.split(/[\\/]/).pop()
    parts.push(`${failed.length} could not be imported (${name}: ${first.message}).`)
  }
  if (skipped > 0) {
    parts.push(`Stopped: ${skipped} ${skipped === 1 ? 'file was' : 'files were'} not imported.`)
  }
  if (processingUnavailable) {
    parts.push(
      'Processing is not available yet, so the pictures were not started. Use Process all once it is.',
    )
  }
  if (notStarted > 0) {
    parts.push(
      `${notStarted} ${notStarted === 1 ? 'picture was' : 'pictures were'} not started. Use Process all to try again.`,
    )
  }
  return parts.join(' ')
}

/**
 * How far this batch has got, failures apart; when the batch's start is not known (after a restart)
 * only how many are left, never an invented total. With nothing running, only the failures.
 * While files are still arriving (`importing`) the total is not known yet, so none is given.
 */
export function batchSummary(
  { active, failed, batch }: BatchCounts,
  importing = false,
): string | null {
  // (also the reading that ends a batch: "80 of 80 done", until the next reading starts afresh)
  if (batch !== null && batch.total > 0) {
    const parts = [importing ? `${batch.done} done so far` : `${batch.done} of ${batch.total} done`]
    if (batch.failed > 0) parts.push(`${batch.failed} failed`)
    return parts.join(' \u00b7 ')
  }
  if (active > 0) return `${active} left`
  return failed > 0 ? `${failed} failed` : null
}
