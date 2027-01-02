import { describe, expect, it } from 'vitest'
import { batchSummary, importSummary } from './messages'

const told = (imported: number, videos: number) =>
  importSummary({
    imported,
    videos,
    failed: [],
    already: 0,
    skipped: 0,
    processingUnavailable: false,
    notStarted: 0,
    mediaToolsMissing: false,
  })

describe('importSummary', () => {
  it('counts pictures and videos apart and says that a video waits for Process', () => {
    expect(told(2, 0)).toBe('Imported 2 images.')
    expect(told(0, 0)).toBe('Imported 0 images.')
    expect(told(1, 1)).toBe(
      'Imported 1 video. Videos do not start by themselves: press Process on the video to find the faces in it.',
    )
    expect(told(5, 2)).toMatch(/^Imported 3 images and 2 videos\. .* press Process on a video /)
  })
})

describe('batchSummary', () => {
  const counts = (total: number, done: number) => ({
    ...{ pictures: 90, videos: 0, done: 0, active: 1, failed: 0, waiting: 0, as_of: '2026-01-01T00:00:00Z' },
    batch: { total, done, failed: 0, active: total - done },
  })

  it('gives no total while files are still arriving, since it is not known yet', () => {
    expect(batchSummary(counts(5, 4), true)).toBe('4 done so far')
    expect(batchSummary(counts(80, 79))).toBe('79 of 80 done')
  })
})
