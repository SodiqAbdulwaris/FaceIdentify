import { describe, expect, it } from 'vitest'
import { importSummary } from './messages'

const told = (imported: number, videos: number) =>
  importSummary({
    imported,
    videos,
    failed: [],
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
