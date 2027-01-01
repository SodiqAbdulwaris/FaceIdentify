import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { keys } from '@/api/keys'
import { apiError, failure, page, renderApp, run } from '@/test/harness'
import { crop, detail, occurrence } from '@/test/fixtures'

vi.mock('../status', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../status')>()),
  ACTIVE_REFETCH_MS: 40,
}))

const SOURCE = '/api/v1/sources/s1'
const media = { path: `${SOURCE}/media`, respond: 'bytes' }
const noFaces = { path: `${SOURCE}/occurrences`, respond: page([]) }
const noRuns = { path: `${SOURCE}/processing-runs`, respond: page([]) }

function open(handlers: Parameters<typeof renderApp>[1]) {
  return renderApp('/library/source/s1', handlers)
}

describe('a source', () => {
  it('shows the image, its facts and where it is kept', async () => {
    open([{ path: SOURCE, respond: detail() }, media, noFaces, noRuns])

    expect(await screen.findByRole('heading', { name: 'beach.png' })).toBeInTheDocument()
    expect(await screen.findByRole('img', { name: 'beach.png' })).toHaveAttribute(
      'src',
      expect.stringMatching(/^blob:/),
    )
    expect(screen.getByText('Not processed')).toBeInTheDocument()
    expect(screen.getByText(/800 × 600 px, 20 KB/)).toBeInTheDocument()
    expect(screen.getByText('In your library')).toBeInTheDocument()
    expect(screen.getByText('This image has not been processed.')).toBeInTheDocument()
    expect(screen.getByText(/Nobody yet/)).toBeInTheDocument()
  })

  it('boxes each face where it is and sends the person to the identity', async () => {
    open([
      { path: SOURCE, respond: detail({ processing_status: 'COMPLETED' }) },
      media,
      {
        path: `${SOURCE}/occurrences`,
        respond: page([
          occurrence({ id: 'o1', identity_id: 'i1' }),
          occurrence({
            id: 'o2',
            identity_id: 'i2',
            representative_observation: {
              id: 'ob2',
              source_id: 's1',
              bounding_box: { x: 0.6, y: 0.3, width: 0.2, height: 0.25 },
              face_crop: crop('s1', 'ob2'),
            },
          }),
        ]),
      },
      noRuns,
    ])

    const first = await screen.findByRole('link', { name: 'Person I1: open' })
    const second = screen.getByRole('link', { name: 'Person I2: open' })

    expect(first).toHaveAttribute('href', '/identities/i1')
    expect(first).toHaveStyle({ left: '20%', top: '10%', width: '40%', height: '50%' })
    expect(second).toHaveAttribute('href', '/identities/i2')
    expect(second).toHaveStyle({ left: '60%', top: '30%', width: '20%', height: '25%' })
    // Once the picture's own size is known the frame takes its proportions, so a tall picture
    // shrunk to the height limit is not left in a frame wider than itself (boxes would drift).
    const picture = first.parentElement!.querySelector('img')!
    Object.defineProperty(picture, 'naturalWidth', { value: 300 })
    Object.defineProperty(picture, 'naturalHeight', { value: 400 })
    fireEvent.load(picture)
    expect(first.parentElement).toHaveStyle({ aspectRatio: '0.75' })
    expect(first.parentElement!.style.width).toBe('min(100%, 52.5vh)') // 70vh at 3:4
    const people = screen.getByRole('heading', { name: 'People in this image' }).parentElement!
    expect(within(people).getByRole('link', { name: 'Person I1' })).toHaveAttribute(
      'href',
      '/identities/i1',
    )
    expect(within(people).getByRole('link', { name: 'Person I2' })).toBeInTheDocument()
  })

  it('draws no box for a face whose observation is not shown, and still lists the person', async () => {
    open([
      { path: SOURCE, respond: detail({ processing_status: 'COMPLETED' }) },
      media,
      {
        path: `${SOURCE}/occurrences`,
        respond: page([occurrence({ representative_observation: null })]),
      },
      noRuns,
    ])

    const people = (await screen.findByRole('heading', { name: 'People in this image' }))
      .parentElement!

    expect(await within(people).findByRole('link', { name: 'Person I1' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Person I1: open' })).toBeNull()
  })

  it('says so when a processed image has no faces', async () => {
    open([
      { path: SOURCE, respond: detail({ processing_status: 'COMPLETED' }) },
      media,
      noFaces,
      noRuns,
    ])

    expect(await screen.findByText('No faces were found in this image.')).toBeInTheDocument()
  })

  it('processes an image that has not been, and tells the person when that is refused', async () => {
    const user = userEvent.setup()
    const { calls } = open([
      { path: SOURCE, respond: detail() },
      media,
      noFaces,
      noRuns,
      { method: 'POST', path: `${SOURCE}/process`, status: 202, respond: run() },
    ])

    await user.click(await screen.findByRole('button', { name: 'Process' }))

    await waitFor(() =>
      expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/process'))).toBe(true),
    )
    expect(screen.queryByRole('status', { name: 'Source notice' })).toBeNull()
  })

  it('shows the backend message when processing is refused', async () => {
    const user = userEvent.setup()
    open([
      { path: SOURCE, respond: detail() },
      media,
      noFaces,
      noRuns,
      {
        method: 'POST',
        path: `${SOURCE}/process`,
        respond: () =>
          failure(409, 'SOURCE_NOT_PROCESSABLE', 'The source cannot be processed now.'),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Process' }))

    expect(await screen.findByRole('status', { name: 'Source notice' })).toHaveTextContent(
      'The source cannot be processed now.',
    )
  })

  it('reprocesses an image that has a result, instead of offering to process it', async () => {
    const user = userEvent.setup()
    const { calls } = open([
      {
        path: SOURCE,
        respond: detail({ processing_status: 'COMPLETED', current_processing_run_id: 'r1' }),
      },
      media,
      noFaces,
      {
        path: `${SOURCE}/processing-runs`,
        respond: page([run({ id: 'r1', state: 'COMPLETED' })]),
      },
      { method: 'POST', path: `${SOURCE}/reprocess`, status: 202, respond: run({ id: 'r2' }) },
    ])

    await user.click(await screen.findByRole('button', { name: 'Reprocess' }))

    await waitFor(() =>
      expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/reprocess'))).toBe(true),
    )
    expect(screen.queryByRole('button', { name: 'Process' })).toBeNull()
  })

  it('offers both reprocessing and a retry when a reprocess failed', async () => {
    open([
      {
        path: SOURCE,
        respond: detail({ processing_status: 'FAILED', current_processing_run_id: 'r1' }),
      },
      media,
      noFaces,
      {
        path: `${SOURCE}/processing-runs`,
        respond: page([run({ id: 'r2', state: 'FAILED' }), run({ id: 'r1', state: 'COMPLETED' })]),
      },
    ])

    expect(await screen.findByRole('button', { name: 'Reprocess' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Process' })).toBeNull() // it has a result
  })

  it('offers no reprocessing while a run is under way, even before the history has loaded', async () => {
    open([
      {
        path: SOURCE,
        respond: detail({ processing_status: 'PENDING', current_processing_run_id: 'r1' }),
      },
      media,
      noFaces,
      noRuns, // (the source itself says a run is under way; the history is not needed)
    ])

    expect(await screen.findByRole('heading', { name: 'beach.png' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reprocess' })).toBeNull()
  })

  it('offers no reprocessing while a run is under way or before a first result', async () => {
    open([
      {
        path: SOURCE,
        respond: detail({ processing_status: 'RUNNING', current_processing_run_id: 'r1' }),
      },
      media,
      noFaces,
      { path: `${SOURCE}/processing-runs`, respond: page([run({ id: 'r2', state: 'RUNNING' })]) },
    ])

    expect(await screen.findByText(/Processing is under way/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reprocess' })).toBeNull()
  })

  it('lists the corrected faces that reprocessing could not match, with why', async () => {
    open([
      {
        path: SOURCE,
        respond: detail({ processing_status: 'COMPLETED', current_processing_run_id: 'r2' }),
      },
      media,
      noFaces,
      noRuns,
      {
        path: `${SOURCE}/reprocess-reviews`,
        respond: {
          items: [
            {
              id: 'e1',
              identity_id: 'i1',
              person: 'Ada',
              reason: 'AMBIGUOUS',
              processing_run_id: 'r2',
              created_at: '2026-11-10T10:00:00Z',
            },
            {
              id: 'e2',
              identity_id: 'i2',
              person: null,
              reason: 'SPACE_CHANGED',
              processing_run_id: 'r2',
              created_at: '2026-11-10T10:00:00Z',
            },
          ],
        },
      },
    ])

    const list = (await screen.findByRole('heading', { name: 'Check after reprocessing' }))
      .parentElement!
    expect(within(list).getByRole('link', { name: 'Ada' })).toHaveAttribute(
      'href',
      '/identities/i1',
    )
    expect(within(list).getByText(/more than one face could be it/)).toBeInTheDocument()
    expect(within(list).getByRole('link', { name: 'A person you corrected' })).toHaveAttribute(
      'href',
      '/identities/i2',
    )
    expect(within(list).getByText(/describes faces differently/)).toBeInTheDocument()
  })

  it('says so when the faces to check cannot be loaded', async () => {
    open([
      { path: SOURCE, respond: detail() },
      media,
      noFaces,
      noRuns,
      {
        path: `${SOURCE}/reprocess-reviews`,
        respond: () => failure(500, 'INTERNAL_ERROR', 'Something went wrong.'),
      },
    ])

    expect(
      await screen.findByText(/faces to check after reprocessing could not be loaded/),
    ).toBeInTheDocument()
  })

  it('lets a queued or running run be cancelled, and says it is under way', async () => {
    const user = userEvent.setup()
    const { calls } = open([
      { path: SOURCE, respond: detail({ processing_status: 'RUNNING' }) },
      media,
      noFaces,
      { path: `${SOURCE}/processing-runs`, respond: page([run({ id: 'r9', state: 'RUNNING' })]) },
      {
        method: 'POST',
        path: '/api/v1/processing-runs/r9/cancel',
        status: 202,
        respond: run({ id: 'r9' }),
      },
    ])

    expect(await screen.findByText(/Processing is under way/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Process' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
    await user.click(await screen.findByRole('button', { name: 'Cancel processing' }))

    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/v1/processing-runs/r9/cancel')).toBe(true),
    )
  })

  it('offers a retry for a run that failed, and shows the history with links to each run', async () => {
    const user = userEvent.setup()
    const { calls } = open([
      { path: SOURCE, respond: detail({ processing_status: 'FAILED' }) },
      media,
      noFaces,
      {
        path: `${SOURCE}/processing-runs`,
        respond: page([
          run({ id: 'r2', state: 'FAILED', requested_at: '2026-02-02T10:00:00Z' }),
          run({ id: 'r1', state: 'CANCELLED', requested_at: '2026-01-01T10:00:00Z' }),
        ]),
      },
      {
        method: 'POST',
        path: '/api/v1/processing-runs/r2/retry',
        status: 202,
        respond: run({ id: 'r3' }),
      },
    ])

    const retry = await screen.findByRole('button', { name: 'Try again' })
    const history = screen.getByRole('heading', { name: 'Processing history' }).parentElement!
    expect(
      within(history)
        .getAllByRole('link')
        .map((l) => l.getAttribute('href')),
    ).toEqual(['/processing/r2', '/processing/r1'])
    await user.click(retry)

    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/v1/processing-runs/r2/retry')).toBe(true),
    )
    // a failed image can also be processed from scratch, but there is nothing to cancel
    expect(screen.getByRole('button', { name: 'Process' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel processing' })).toBeNull()
    expect(screen.queryByText(/Processing is under way/)).toBeNull()
  })

  it('offers no retry when the file is gone, whatever happened before', async () => {
    open([
      { path: SOURCE, respond: detail({ availability: 'MISSING', processing_status: 'FAILED' }) },
      noFaces,
      { path: `${SOURCE}/processing-runs`, respond: page([run({ state: 'FAILED' })]) },
    ])

    await screen.findByText(/The file for this image is missing/)

    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Process' })).toBeNull()
  })

  it('offers no retry while the image is in the recycle bin', async () => {
    open([
      { path: SOURCE, respond: detail({ state: 'RECYCLED', processing_status: 'FAILED' }) },
      media,
      noFaces,
      { path: `${SOURCE}/processing-runs`, respond: page([run({ state: 'FAILED' })]) },
    ])

    await screen.findByRole('note')

    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  it('says so when the processing history cannot be loaded', async () => {
    open([
      { path: SOURCE, respond: detail() },
      media,
      noFaces,
      {
        path: `${SOURCE}/processing-runs`,
        ...apiError('LIBRARY_UNAVAILABLE', 'The library is not available.', 503),
      },
    ])

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The processing history could not be loaded: The library is not available.',
    )
    expect(screen.queryByText('This image has not been processed.')).toBeNull()
  })

  it('says a referenced image stays where it was', async () => {
    open([
      { path: SOURCE, respond: detail({ storage_mode: 'REFERENCED' }) },
      media,
      noFaces,
      noRuns,
    ])

    expect(await screen.findByText('Where it was')).toBeInTheDocument()
    expect(screen.queryByText('In your library')).toBeNull()
  })

  it('refreshes the image, the library and the people after a request', async () => {
    const user = userEvent.setup()
    const { calls, queryClient } = open([
      { path: SOURCE, respond: detail() },
      media,
      noFaces,
      noRuns,
      { method: 'POST', path: `${SOURCE}/process`, status: 202, respond: run() },
    ])
    await screen.findByRole('button', { name: 'Process' })
    queryClient.setQueryData(keys.sources, { pages: [], pageParams: [] }) // the library list, cached
    queryClient.setQueryData(keys.identities, { pages: [], pageParams: [] })

    await user.click(screen.getByRole('button', { name: 'Process' }))

    await waitFor(() => expect(calls.filter((c) => c.path === SOURCE).length).toBeGreaterThan(1))
    expect(queryClient.getQueryState(keys.sources)?.isInvalidated).toBe(true)
    expect(queryClient.getQueryState(keys.identities)?.isInvalidated).toBe(true)
  })

  it('says when the file is missing and offers nothing that needs it', async () => {
    const { calls } = open([
      { path: SOURCE, respond: detail({ availability: 'MISSING', original: null }) },
      noFaces,
      noRuns,
    ])

    expect(await screen.findByText(/The file for this image is missing/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Process' })).toBeNull()
    expect(calls.some((c) => c.path.endsWith('/media'))).toBe(false)
  })

  it('tells the person when the image is not in the library', async () => {
    open([
      {
        path: SOURCE,
        ...apiError('SOURCE_NOT_FOUND', 'The requested source could not be found.', 404),
      },
    ])

    expect(
      await screen.findByRole('heading', { name: 'This image is not in your library' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to the library' })).toHaveAttribute(
      'href',
      '/library',
    )
  })

  it('shows the backend message for any other failure', async () => {
    open([
      { path: SOURCE, ...apiError('LIBRARY_UNAVAILABLE', 'The library is not available.', 503) },
    ])

    expect(
      await screen.findByRole('heading', { name: 'This image could not be loaded' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('The library is not available.')
  })

  it('shows a failed image load as such', async () => {
    open([
      { path: SOURCE, respond: detail() },
      {
        path: `${SOURCE}/media`,
        ...apiError('SOURCE_FILE_MISSING', 'The original file is not available.', 404),
      },
      noFaces,
      noRuns,
    ])

    expect(await screen.findByText('The image could not be loaded.')).toBeInTheDocument()
  })

  it('keeps the history fresh while a run is under way, and stops when it is over', async () => {
    let state = 'RUNNING'
    const { calls } = open([
      { path: SOURCE, respond: detail({ processing_status: 'RUNNING' }) },
      media,
      noFaces,
      { path: `${SOURCE}/processing-runs`, respond: () => page([run({ state })]) },
    ])
    await screen.findByText(/Processing is under way/)

    state = 'COMPLETED'
    await waitFor(() => expect(screen.getAllByText('Done').length).toBeGreaterThan(0))

    const looked = calls.filter((c) => c.path.endsWith('/processing-runs')).length
    await new Promise((resolve) => setTimeout(resolve, 200))
    expect(calls.filter((c) => c.path.endsWith('/processing-runs')).length).toBe(looked)
  })

  it('offers to move an image to the recycle bin, and to bring it back when it is there', async () => {
    const user = userEvent.setup()
    let state = 'ACTIVE'
    const { calls } = open([
      { path: SOURCE, respond: () => detail({ state }) },
      {
        method: 'DELETE',
        path: SOURCE,
        status: 204,
        respond: () => {
          state = 'RECYCLED'
          return null
        },
      },
      {
        method: 'POST',
        path: `${SOURCE}/restore`,
        respond: () => {
          state = 'ACTIVE'
          return detail({ state })
        },
      },
      media,
      noFaces,
      noRuns,
    ])

    await user.click(await screen.findByRole('button', { name: 'Move to the recycle bin' }))

    expect(await screen.findByRole('note')).toHaveTextContent('in the recycle bin')
    expect(screen.queryByRole('button', { name: 'Process' })).toBeNull() // not processed from the bin
    await user.click(screen.getByRole('button', { name: 'Restore from the recycle bin' }))
    expect(await screen.findByRole('button', { name: 'Move to the recycle bin' })).toBeEnabled()
    expect(screen.queryByRole('note')).toBeNull()
    expect(calls.filter((c) => c.method !== 'GET').map((c) => c.method)).toEqual(['DELETE', 'POST'])
  })

  it('leaves the page, and lets go of the picture, when its image is deleted for good', async () => {
    const user = userEvent.setup()
    const { router, unexpected } = open([
      { path: SOURCE, respond: detail({ state: 'RECYCLED' }) },
      { method: 'POST', path: `${SOURCE}/permanent-delete`, status: 204, respond: () => null },
      { path: '/api/v1/sources', respond: page([]) },
      media,
      noFaces,
      noRuns,
    ])
    await screen.findByRole('img', { name: 'beach.png' }) // the pixels are loaded and shown
    const made = vi.mocked(URL.createObjectURL).mock.results.map((r) => r.value as string)

    await user.click(screen.getByRole('button', { name: 'Delete beach.png permanently' }))
    await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/library'))
    // The router state changes before React commits the new page: wait for the picture to go.
    await waitFor(() => expect(screen.queryByRole('img', { name: 'beach.png' })).toBeNull())
    await waitFor(() =>
      expect(vi.mocked(URL.revokeObjectURL).mock.calls.map((c) => c[0])).toContain(made.at(-1)),
    )
    expect(unexpected).toEqual([])
  })

  it('carries the warning about unfinished cleanup to the library it returns to', async () => {
    const user = userEvent.setup()
    open([
      { path: SOURCE, respond: detail({ state: 'RECYCLED' }) },
      {
        method: 'POST',
        path: `${SOURCE}/permanent-delete`,
        status: 202,
        respond: () => ({ state: 'DELETING', outstanding: ['the write-ahead log'] }),
      },
      { path: '/api/v1/sources', respond: page([]) },
      media,
      noFaces,
      noRuns,
    ])
    await user.click(await screen.findByRole('button', { name: 'Delete beach.png permanently' }))
    await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'tried again the next time the app starts',
    )
  })

  it('never shows cached bytes of an image that is no longer available', async () => {
    const { queryClient } = open([
      { path: SOURCE, respond: detail({ state: 'DELETING', availability: 'DELETING' }) },
      noFaces,
      noRuns,
    ])
    queryClient.setQueryData(['source', 's1', 'media'], new Blob(['pixels']))

    await screen.findByRole('heading', { name: 'beach.png' })

    expect(screen.queryByRole('img', { name: 'beach.png' })).toBeNull()
  })

  it('offers to delete an image for good only while it is in the recycle bin', async () => {
    const user = userEvent.setup()
    let state = 'ACTIVE'
    const { calls } = open([
      { path: SOURCE, respond: () => detail({ state }) },
      {
        method: 'DELETE',
        path: SOURCE,
        status: 204,
        respond: () => {
          state = 'RECYCLED'
          return null
        },
      },
      {
        method: 'POST',
        path: `${SOURCE}/permanent-delete`,
        status: 204,
        respond: () => null,
      },
      media,
      noFaces,
      noRuns,
    ])
    await screen.findByRole('button', { name: 'Move to the recycle bin' })
    expect(screen.queryByRole('button', { name: /permanently/ })).toBeNull() // not from the library

    await user.click(screen.getByRole('button', { name: 'Move to the recycle bin' }))
    await user.click(await screen.findByRole('button', { name: 'Delete beach.png permanently' }))
    await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

    await waitFor(() =>
      expect(
        calls.some((c) => c.method === 'POST' && c.path === `${SOURCE}/permanent-delete`),
      ).toBe(true),
    )
  })

  describe('a video', () => {
    const video = (over: Record<string, unknown> = {}) =>
      detail({
        type: 'VIDEO',
        display_name: 'party.mp4',
        mime_type: 'video/mp4',
        width: 1920,
        height: 1080,
        duration_ms: 3_725_000,
        ...over,
      })

    it('shows who appears when, and never downloads the video', async () => {
      const { calls } = open([
        { path: SOURCE, respond: video({ processing_status: 'COMPLETED' }) },
        {
          path: `${SOURCE}/occurrences`,
          respond: page([
            occurrence({ id: 'o1', kind: 'TRACK', start_ms: 261_000, end_ms: 287_000 }),
            occurrence({ id: 'o2', kind: 'TRACK', start_ms: 3_600_000, end_ms: 3_600_000 }),
            occurrence({ id: 'o3', identity_id: 'i2', kind: 'TRACK', start_ms: 0, end_ms: 5_000 }),
          ]),
        },
        noRuns,
      ])

      expect(await screen.findByText(/Video, 1:02:05 long, 1920 × 1080/)).toBeInTheDocument()
      expect(await screen.findByRole('heading', { name: 'Appearances' })).toBeInTheDocument()
      expect(screen.getByText('4:21 to 4:47, at 1:00:00')).toBeInTheDocument()
      expect(screen.getByText('0:00 to 0:05')).toBeInTheDocument()
      expect(screen.getByRole('heading', { name: 'People in this video' })).toBeInTheDocument()
      expect(screen.queryByRole('heading', { name: 'Faces' })).toBeNull()
      expect(calls.some((c) => c.path.endsWith('/media'))).toBe(false)
    })

    it('pauses a running video and shows how far it has got', async () => {
      const user = userEvent.setup()
      const running = run({
        id: 'r9',
        state: 'RUNNING',
        started_at: new Date(Date.now() - 60_000).toISOString(),
        job: { id: 'j9', state: 'RUNNING', priority: 'NORMAL', attempt_number: 1, progress: { completed: 25, total: 100 } },
      })
      const { calls } = open([
        { path: SOURCE, respond: video({ processing_status: 'RUNNING' }) },
        noFaces,
        { path: `${SOURCE}/processing-runs`, respond: page([running]) },
        { method: 'POST', path: '/api/v1/jobs/j9/pause', status: 202, respond: running },
      ])

      const bar = await screen.findByRole('progressbar', { name: 'Video processed' })
      expect(bar).toHaveAttribute('aria-valuenow', '25')
      expect(screen.getByText(/25% of the video checked, about 3:0\d left/)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull()
      await user.click(screen.getByRole('button', { name: 'Pause' }))

      await waitFor(() => expect(calls.some((c) => c.path === '/api/v1/jobs/j9/pause')).toBe(true))
    })

    it('resumes a paused video, which can also be cancelled', async () => {
      const user = userEvent.setup()
      const paused = run({
        id: 'r9',
        state: 'PAUSED',
        job: { id: 'j9', state: 'PAUSED', priority: 'NORMAL', attempt_number: 1, progress: null },
      })
      const { calls } = open([
        { path: SOURCE, respond: video({ processing_status: 'PAUSED' }) },
        noFaces,
        { path: `${SOURCE}/processing-runs`, respond: page([paused]) },
        { method: 'POST', path: '/api/v1/jobs/j9/resume', status: 202, respond: paused },
      ])

      expect(await screen.findByRole('button', { name: 'Cancel processing' })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Pause' })).toBeNull()
      expect(screen.queryByRole('progressbar')).toBeNull()  // no progress recorded yet
      await user.click(screen.getByRole('button', { name: 'Resume' }))

      await waitFor(() => expect(calls.some((c) => c.path === '/api/v1/jobs/j9/resume')).toBe(true))
    })
  })
})
