import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { FolderChoice } from '@/native/backend'
import { useUi } from '@/state/ui'
import { crop, identity } from '@/test/fixtures'
import { Reply, apiError, failure, page, renderApp, run, source } from '@/test/harness'

const chooseFolder = vi.hoisted(() => vi.fn<() => Promise<FolderChoice | null>>())
const chooseImages = vi.hoisted(() => vi.fn<() => Promise<string[]>>())
const libraryInOneDrive = vi.hoisted(() => vi.fn<() => Promise<boolean>>())
vi.mock('@/native/backend', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/native/backend')>()),
  chooseFolder,
  chooseImages,
  libraryInOneDrive,
}))

const SOURCES = '/api/v1/sources'
const media = { path: /\/api\/v1\/sources\/[^/]+\/preview/, respond: 'bytes' }

beforeEach(() => {
  useUi.setState({ importRun: null, importResult: null, idleSince: null })
  chooseFolder.mockReset()
  chooseImages.mockReset()
  libraryInOneDrive.mockReset().mockResolvedValue(false)
})

describe('the library', () => {
  it('warns when OneDrive uploads it and leads to where the folder is chosen', async () => {
    libraryInOneDrive.mockResolvedValue(true)
    renderApp('/library', [{ path: SOURCES, respond: page([]) }])

    const warning = await screen.findByRole('status', {
      name: 'Library in OneDrive',
    })
    expect(within(warning).getByRole('link', { name: /Setup/ })).toHaveAttribute('href', '/setup')
  })

  it('offers explicit retry after video import reports missing media tools', async () => {
    chooseImages.mockResolvedValue(['C:\\clips\\video.mp4'])
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([]) },
      {
        method: 'POST',
        path: `${SOURCES}/import`,
        respond: () => failure(503, 'MEDIA_TOOLS_UNAVAILABLE', 'Video support is unavailable.'),
      },
      {
        method: 'POST',
        path: '/api/v1/runtime/ffmpeg/retry',
        respond: { available: true },
      },
    ])
    await userEvent.click(await screen.findByRole('button', { name: 'Import photos and videos' }))
    await userEvent.click(
      await screen.findByRole('button', {
        name: 'Retry video and camera support',
      }),
    )
    expect(
      await screen.findByText('Video and camera support is ready. Try importing again.'),
    ).toBeInTheDocument()
    expect(
      calls.some((call) => call.path === '/api/v1/runtime/ffmpeg/retry' && call.method === 'POST'),
    ).toBe(true)
  })

  it('lets go of an image address when the screen goes away', async () => {
    const { unmount } = renderApp('/library', [{ path: SOURCES, respond: page([source()]) }, media])
    await screen.findByRole('img', { name: 'beach.png' })
    const made = vi.mocked(URL.createObjectURL).mock.results.map((r) => r.value as string)

    unmount()

    expect(made.length).toBeGreaterThan(0)
    expect(vi.mocked(URL.revokeObjectURL).mock.calls.map((c) => c[0])).toEqual(
      expect.arrayContaining(made),
    )
  })

  it('shows a plain placeholder for a video and never asks for it as a picture', async () => {
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: page([source({ id: 'v1', type: 'VIDEO', display_name: 'clip.mp4' })]),
      },
      media,
    ])

    expect(await screen.findByRole('img', { name: 'clip.mp4 (a video)' })).toHaveTextContent(
      'Video',
    )
    expect(calls.some((call) => call.path.endsWith('/preview'))).toBe(false) // (no broken image)
  })

  it('invites the user to import images when there are none', async () => {
    renderApp('/library', [{ path: SOURCES, respond: page([]) }])

    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Import photos and videos' })).toBeEnabled()
  })

  it('lists the sources with their status and shows each image fetched with the token', async () => {
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: page([
          source({
            id: 's1',
            display_name: 'beach.png',
            processing_status: 'COMPLETED',
          }),
          source({
            id: 's2',
            display_name: 'party.jpg',
            processing_status: 'RUNNING',
          }),
        ]),
      },
      media,
    ])

    const beach = (await screen.findByText('beach.png')).closest('li')!
    const party = screen.getByText('party.jpg').closest('li')!

    expect(within(beach).getByText('Done')).toBeInTheDocument()
    expect(within(party).getByText('Processing')).toBeInTheDocument()
    expect(await within(beach).findByRole('img', { name: 'beach.png' })).toHaveAttribute(
      'src',
      expect.stringMatching(/^blob:/),
    )
    const mediaCall = calls.find((c) => c.path === '/api/v1/sources/s1/preview')!
    expect(mediaCall.authorization).toBe('Bearer test-token')
    expect(calls.find((c) => c.path === SOURCES)!.query.get('state')).toBe('ACTIVE')
  })

  it('offers Process only where processing can start, and says when the file is missing', async () => {
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: page([
          source({ id: 's1', display_name: 'new.png' }),
          source({
            id: 's2',
            display_name: 'busy.png',
            processing_status: 'RUNNING',
          }),
          source({
            id: 's3',
            display_name: 'done.png',
            processing_status: 'COMPLETED',
          }),
          source({
            id: 's4',
            display_name: 'failed.png',
            processing_status: 'FAILED',
          }),
          source({
            id: 's5',
            display_name: 'gone.png',
            availability: 'MISSING',
          }),
        ]),
      },
      media,
    ])

    await screen.findByText('new.png')

    const buttons = screen.getAllByRole('button', { name: /^Process / }).map((b) => b.textContent)
    expect(screen.getAllByRole('button', { name: /^Process / })).toHaveLength(2) // new, failed
    expect(buttons).toEqual(['Process', 'Process'])
    expect(screen.getByRole('button', { name: 'Process new.png' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Process failed.png' })).toBeInTheDocument()
    const gone = screen.getByText('gone.png').closest('li')!
    expect(within(gone).getByText('The file is missing')).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/v1/sources/s5/'))).toBe(false)
  })

  it('requests processing and refreshes the list', async () => {
    const user = userEvent.setup()
    let status = 'NOT_PROCESSED'
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: () => page([source({ processing_status: status })]),
      },
      media,
      {
        method: 'POST',
        path: '/api/v1/sources/s1/process',
        status: 202,
        respond: () => {
          status = 'PENDING'
          return run()
        },
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Process beach.png' }))

    expect(await screen.findByText('Queued')).toBeInTheDocument()
    expect(calls.filter((c) => c.method === 'POST' && c.path.endsWith('/process'))).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Process beach.png' })).toBeNull()
  })

  it('disables Process for the image being requested, and only that one', async () => {
    const user = userEvent.setup()
    let answer: (reply: Reply) => void = () => undefined
    renderApp('/library', [
      {
        path: SOURCES,
        respond: page([
          source({ id: 's1', display_name: 'one.png' }),
          source({ id: 's2', display_name: 'two.png' }),
        ]),
      },
      media,
    ])
    const scripted = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      if (init?.method !== 'POST') return scripted(input, init)
      return new Promise((resolve) => {
        answer = (reply) =>
          resolve(new Response(JSON.stringify(reply.body), { status: reply.status }))
      })
    })

    await user.click(await screen.findByRole('button', { name: 'Process one.png' }))

    expect(screen.getByRole('button', { name: 'Process one.png' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Process two.png' })).toBeEnabled()
    answer(new Reply(202, run()))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Process one.png' })).toBeEnabled(),
    )
  })

  it('keeps a button disabled while its own request is out, whatever is clicked next', async () => {
    const user = userEvent.setup()
    renderApp('/library', [
      {
        path: SOURCES,
        respond: page([
          source({ id: 's1', display_name: 'one.png' }),
          source({ id: 's2', display_name: 'two.png' }),
        ]),
      },
      media,
    ])
    const scripted = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input, init) =>
      init?.method === 'POST' ? new Promise<Response>(() => undefined) : scripted(input, init),
    )

    await user.click(await screen.findByRole('button', { name: 'Process one.png' }))
    await user.click(screen.getByRole('button', { name: 'Process two.png' }))

    expect(screen.getByRole('button', { name: 'Process one.png' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Process two.png' })).toBeDisabled()
  })

  it('refreshes the newest run (and so the policy notice) after a request', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        method: 'POST',
        path: '/api/v1/sources/s1/process',
        status: 202,
        respond: run(),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Process beach.png' }))

    await waitFor(() =>
      expect(calls.filter((c) => c.path === '/api/v1/processing-runs').length).toBeGreaterThan(1),
    )
  })

  it('shows the backend message when processing cannot start', async () => {
    const user = userEvent.setup()
    renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        method: 'POST',
        path: '/api/v1/sources/s1/process',
        ...apiError('PROCESSING_UNAVAILABLE', 'No processing configuration is available.', 503),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Process beach.png' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'No processing configuration is available.',
    )
  })

  it('pages through a long library on request', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: (call) =>
          call.query.get('cursor') === 'next-page'
            ? page([source({ id: 's2', display_name: 'second.png' })])
            : page([source({ id: 's1', display_name: 'first.png' })], 'next-page'),
      },
      media,
    ])

    await user.click(await screen.findByRole('button', { name: 'Load more' }))

    expect(await screen.findByText('second.png')).toBeInTheDocument()
    expect(screen.getByText('first.png')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull()
    expect(calls.filter((c) => c.path === SOURCES).map((c) => c.query.get('cursor'))).toEqual([
      null,
      'next-page',
    ])
  })

  it('says so when the library cannot be loaded', async () => {
    renderApp('/library', [
      {
        path: SOURCES,
        ...apiError('LIBRARY_UNAVAILABLE', 'The library is not available.', 503),
      },
    ])

    expect(await screen.findByRole('alert')).toHaveTextContent('The library is not available.')
  })
})

describe('importing a folder', () => {
  const folder = (found: Partial<FolderChoice> = {}): FolderChoice => ({
    folder: 'C:\\trip',
    files: ['C:\\trip\\a.png', 'C:\\trip\\old.png', 'C:\\trip\\clip.mp4'],
    videos: 1,
    bytes: 3_400_000_000,
    unsupported: 2,
    unreadable: 1,
    ...found,
  })

  it('says what it holds, and imports only after the person agrees, leaving out what is known', async () => {
    const user = userEvent.setup()
    chooseFolder.mockResolvedValue(folder())
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([]) },
      {
        method: 'POST',
        path: `${SOURCES}/import`,
        respond: (call) => {
          const { path } = call.body as { path: string }
          if (path.endsWith('old.png')) {
            return failure(409, 'SOURCE_ALREADY_IMPORTED', 'This file is in your library.')
          }
          return new Reply(201, source(path.endsWith('.mp4') ? { id: 'v1', type: 'VIDEO' } : {}))
        },
      },
      { method: 'POST', path: '/api/v1/sources/s1/process', status: 202, respond: run() },
    ])
    await user.click(await screen.findByRole('button', { name: 'Import a folder' }))

    const question = await screen.findByRole('group', { name: 'Import a folder' })
    expect(question).toHaveTextContent('Import 2 photos and 1 video from C:\\trip and its subfolders?')
    expect(question).toHaveTextContent('up to 3.4 GB')
    expect(question).toHaveTextContent('2 pictures are of a kind FaceIdentify cannot read')
    expect(question).toHaveTextContent('1 folder or file could not be read')
    expect(calls.filter((c) => c.path === `${SOURCES}/import`)).toEqual([])
    expect(document.activeElement).toHaveTextContent(/^Import 2 photos and 1 video from/)
    await user.click(within(question).getByRole('button', { name: 'Import' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      /^Imported 1 image and 1 video\..*1 was left out: your library or its recycle bin already has it\.$/,
    )
    expect(calls.filter((c) => c.path === `${SOURCES}/import`).map((c) => c.body)).toEqual(
      folder().files.map((path) => ({ path, storage_mode: 'MANAGED', skip_existing: true })),
    )
    expect(screen.queryByRole('group', { name: 'Import a folder' })).not.toBeInTheDocument()
  })

  it('keeps a second import from starting while the folder is being looked through', async () => {
    const user = userEvent.setup()
    let found: (choice: FolderChoice | null) => void = () => {}
    chooseFolder.mockReturnValueOnce(new Promise((done) => (found = done)))
    renderApp('/library', [{ path: SOURCES, respond: page([]) }])
    await user.click(await screen.findByRole('button', { name: 'Import a folder' }))

    const photos = screen.getByRole('button', { name: 'Import photos and videos' })
    expect(screen.getByRole('button', { name: 'Looking in the folder…' })).toBeDisabled()
    expect(photos).toBeDisabled()
    found(folder())
    await screen.findByRole('group', { name: 'Import a folder' })
    expect(photos).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(photos).toBeEnabled()
  })

  it('imports nothing when the person cancels, here or in the picker', async () => {
    const user = userEvent.setup()
    chooseFolder.mockResolvedValueOnce(null).mockResolvedValueOnce(folder())
    const { calls } = renderApp('/library', [{ path: SOURCES, respond: page([]) }])
    const button = await screen.findByRole('button', { name: 'Import a folder' })
    await user.click(button)
    await user.click(button)
    await user.click(await screen.findByRole('button', { name: 'Cancel' }))

    expect(screen.queryByRole('group', { name: 'Import a folder' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Library' })).toHaveFocus()
    expect(calls.filter((c) => c.method === 'POST')).toEqual([])
  })

  it('says when a folder holds nothing to import, or cannot be read', async () => {
    const user = userEvent.setup()
    chooseFolder
      .mockResolvedValueOnce(folder({ files: [], videos: 0, bytes: 0, unsupported: 1, unreadable: 0 }))
      .mockRejectedValueOnce('access denied')
    renderApp('/library', [{ path: SOURCES, respond: page([]) }])
    await user.click(await screen.findByRole('button', { name: 'Import a folder' }))

    const question = await screen.findByRole('group', { name: 'Import a folder' })
    expect(question).toHaveTextContent('No photos or videos to import were found in C:\\trip.')
    expect(question).toHaveTextContent('1 picture is of a kind')
    expect(within(question).queryByRole('button', { name: 'Import' })).not.toBeInTheDocument()
    await user.click(within(question).getByRole('button', { name: 'Close' }))
    await user.click(screen.getByRole('button', { name: 'Import a folder' }))

    expect(await screen.findByText('The folder could not be read.')).toBeInTheDocument()
  })
})

describe('importing', () => {
  it('imports each chosen image and reports how many worked and why one did not', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\pictures\\a.png', 'C:\\pictures\\b.gif'])
    let imported = false
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: () => page(imported ? [source({ display_name: 'a.png' })] : []),
      },
      media,
      {
        method: 'POST',
        path: `${SOURCES}/import`,
        respond: (call) => {
          if ((call.body as { path: string }).path.endsWith('.gif')) {
            return failure(
              415,
              'MEDIA_FORMAT_UNSUPPORTED',
              'Only JPEG, PNG, BMP, WebP and AVIF images are supported.',
            )
          }
          imported = true
          return new Reply(201, source({ display_name: 'a.png' }))
        },
      },
      {
        method: 'POST',
        path: '/api/v1/sources/s1/process',
        status: 202,
        respond: run(),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'Imported 1 image. 1 could not be imported (b.gif: Only JPEG, PNG, BMP, WebP and AVIF images are supported.).',
    )
    const imports = calls.filter((c) => c.path === `${SOURCES}/import`)
    expect(imports.map((c) => c.body)).toEqual([
      { path: 'C:\\pictures\\a.png', storage_mode: 'MANAGED', skip_existing: false },
      { path: 'C:\\pictures\\b.gif', storage_mode: 'MANAGED', skip_existing: false },
    ])
    await waitFor(() => expect(screen.getByText('a.png')).toBeInTheDocument())
  })

  it('reports a clean import without mentioning failures', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\pictures\\a.png', 'C:\\pictures\\b.png'])
    renderApp('/library', [
      { path: SOURCES, respond: page([]) },
      media,
      {
        method: 'POST',
        path: `${SOURCES}/import`,
        status: 201,
        respond: source(),
      },
      {
        method: 'POST',
        path: '/api/v1/sources/s1/process',
        status: 202,
        respond: run(),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))

    const notice = await screen.findByRole('status', {
      name: 'Library notice',
    })
    expect(notice).toHaveTextContent(/^Imported 2 images\.$/)
  })

  it('does nothing when the user cancels the file dialog', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue([])
    const { calls } = renderApp('/library', [{ path: SOURCES, respond: page([]) }])

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))

    await waitFor(() => expect(screen.getByRole('button', { name: 'Import photos and videos' })).toBeEnabled())
    expect(calls.some((c) => c.path.endsWith('/import'))).toBe(false)
    expect(screen.queryByRole('status', { name: 'Library notice' })).toBeNull()
  })

  it('moves an image to the recycle bin with one click and refreshes the library', async () => {
    const user = userEvent.setup()
    let recycled = false
    const { calls, queryClient } = renderApp('/library', [
      {
        path: SOURCES,
        respond: () => page(recycled ? [] : [source({ id: 's1', display_name: 'beach.png' })]),
      },
      {
        method: 'DELETE',
        path: `${SOURCES}/s1`,
        status: 204,
        respond: () => {
          recycled = true
          return null
        },
      },
      media,
    ])

    queryClient.setQueryData(['source', 's1'], { state: 'ACTIVE' }) // as if its page was visited
    await screen.findByRole('button', {
      name: 'Move beach.png to the recycle bin',
    })
    expect(screen.queryByRole('button', { name: /permanently/ })).toBeNull() // only from the bin
    await user.click(screen.getByRole('button', { name: 'Move beach.png to the recycle bin' }))

    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'DELETE' && c.path === `${SOURCES}/s1`)).toBe(true)
    // a cached page for this image must not keep showing it as active
    expect(queryClient.getQueryState(['source', 's1'])?.isInvalidated).toBe(true)
  })

  it('shows what was recycled in the recycle bin, where it can be restored, not processed', async () => {
    const user = userEvent.setup()
    let restored = false
    const { calls } = renderApp('/library', [
      {
        path: SOURCES,
        respond: (call) =>
          call.query.get('state') === 'RECYCLED'
            ? page(restored ? [] : [source({ id: 's1', display_name: 'beach.png' })])
            : page([]),
      },
      {
        method: 'POST',
        path: `${SOURCES}/s1/restore`,
        respond: () => {
          restored = true
          return source({ id: 's1' })
        },
      },
      media,
    ])
    await screen.findByText('Nothing here yet')

    await user.click(screen.getByRole('button', { name: 'Recycle bin' }))

    expect(await screen.findByRole('heading', { name: 'Recycle bin' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Import photos and videos' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Process/ })).toBeNull()
    await screen.findByRole('button', { name: 'Restore beach.png' })
    expect(screen.queryByRole('button', { name: /to the recycle bin/ })).toBeNull() // already there
    await user.click(screen.getByRole('button', { name: 'Restore beach.png' }))
    expect(await screen.findByText('The recycle bin is empty')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST' && c.path === `${SOURCES}/s1/restore`)).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Library' }))
    expect(await screen.findByRole('heading', { name: 'Library' })).toBeInTheDocument()
  })

  describe('deleting an image in the recycle bin for good', () => {
    const inTheBin = (permanent: Record<string, unknown>) => {
      let gone = false
      return renderApp('/library', [
        {
          path: SOURCES,
          respond: (call) =>
            call.query.get('state') === 'RECYCLED'
              ? page(gone ? [] : [source({ id: 's1', display_name: 'beach.png' })])
              : page([]),
        },
        {
          method: 'POST',
          path: `${SOURCES}/s1/permanent-delete`,
          ...permanent,
          respond: () => {
            gone = permanent.status === 204
            return permanent.status === 204 ? null : { state: 'DELETING', outstanding: ['x'] }
          },
        },
        media,
      ])
    }

    it('asks first, can be cancelled, and then removes the image', async () => {
      const user = userEvent.setup()
      const { calls } = inTheBin({ status: 204 })
      await user.click(await screen.findByRole('button', { name: 'Recycle bin' }))
      const open = () => screen.findByRole('button', { name: 'Delete beach.png permanently' })

      await user.click(await open())
      expect(screen.getByRole('alertdialog')).toHaveTextContent('cannot be brought back')
      await user.click(screen.getByRole('button', { name: 'Keep it' }))
      expect(screen.queryByRole('alertdialog')).toBeNull()
      expect(calls.some((c) => c.path.endsWith('/permanent-delete'))).toBe(false) // nothing sent yet

      await user.click(await open())
      await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

      expect(await screen.findByText('The recycle bin is empty')).toBeInTheDocument()
      expect(calls.filter((c) => c.path.endsWith('/permanent-delete'))).toHaveLength(1)
    })

    it('moves focus to the safe answer, and gives it back on Escape', async () => {
      const user = userEvent.setup()
      inTheBin({ status: 204 })
      await user.click(await screen.findByRole('button', { name: 'Recycle bin' }))

      await user.click(
        await screen.findByRole('button', {
          name: 'Delete beach.png permanently',
        }),
      )

      expect(screen.getByRole('button', { name: 'Keep it' })).toHaveFocus()
      expect(screen.getByRole('alertdialog')).toHaveAccessibleDescription(/cannot be brought back/)
      await user.keyboard('{Escape}')
      expect(screen.queryByRole('alertdialog')).toBeNull()
      expect(screen.getByRole('button', { name: 'Delete beach.png permanently' })).toHaveFocus()
    })

    it('forgets everything it had fetched for the image, bytes included', async () => {
      const user = userEvent.setup()
      const { queryClient } = inTheBin({ status: 204 })
      await user.click(await screen.findByRole('button', { name: 'Recycle bin' }))
      queryClient.setQueryData(['source', 's1', 'media'], new Blob(['pixels']))
      queryClient.setQueryData(['runs'], [])
      queryClient.setQueryData(['search', 'beach', 'include'], {
        query: 'beach',
      })

      await user.click(
        await screen.findByRole('button', {
          name: 'Delete beach.png permanently',
        }),
      )
      await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

      expect(await screen.findByText('The recycle bin is empty')).toBeInTheDocument()
      expect(queryClient.getQueryData(['source', 's1', 'media'])).toBeUndefined()
      expect(queryClient.getQueryData(['search', 'beach', 'include'])).toBeUndefined()
      expect(queryClient.getQueryState(['runs'])?.isInvalidated).toBe(true)
    })

    it('removes the card at once, even when the list cannot be refreshed afterwards', async () => {
      const user = userEvent.setup()
      let deleted = false
      renderApp('/library', [
        {
          path: SOURCES,
          respond: (call) =>
            call.query.get('state') !== 'RECYCLED'
              ? page([])
              : deleted
                ? failure(500, 'INTERNAL_ERROR', 'The list could not be read.')
                : page([source({ id: 's1', display_name: 'beach.png' })]),
        },
        {
          method: 'POST',
          path: `${SOURCES}/s1/permanent-delete`,
          status: 204,
          respond: () => {
            deleted = true
            return null
          },
        },
        media,
      ])
      await user.click(await screen.findByRole('button', { name: 'Recycle bin' }))
      await screen.findByRole('img', { name: 'beach.png' })

      await user.click(screen.getByRole('button', { name: 'Delete beach.png permanently' }))
      await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

      await waitFor(() => expect(screen.queryByRole('img', { name: 'beach.png' })).toBeNull())
      expect(screen.queryByText('beach.png')).toBeNull()
    })

    it('says so when part of the deletion could not finish yet', async () => {
      const user = userEvent.setup()
      inTheBin({ status: 202 })
      await user.click(await screen.findByRole('button', { name: 'Recycle bin' }))

      await user.click(
        await screen.findByRole('button', {
          name: 'Delete beach.png permanently',
        }),
      )
      await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

      expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
        'tried again the next time the app starts',
      )
    })

    it('says why it was refused and leaves the image where it is', async () => {
      const user = userEvent.setup()
      renderApp('/library', [
        {
          path: SOURCES,
          respond: (call) =>
            call.query.get('state') === 'RECYCLED'
              ? page([source({ id: 's1', display_name: 'beach.png' })])
              : page([]),
        },
        {
          method: 'POST',
          path: `${SOURCES}/s1/permanent-delete`,
          ...apiError('SOURCE_BUSY', 'The source is being processed; cancel that first.', 409),
        },
        media,
      ])
      await user.click(await screen.findByRole('button', { name: 'Recycle bin' }))

      await user.click(
        await screen.findByRole('button', {
          name: 'Delete beach.png permanently',
        }),
      )
      await user.click(screen.getByRole('button', { name: 'Yes, delete it' }))

      expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
        'being processed',
      )
      expect(screen.getByRole('img', { name: 'beach.png' })).toBeInTheDocument()
      // the question closed on the refusal: focus is back on the button that opened it
      expect(screen.getByRole('button', { name: 'Delete beach.png permanently' })).toHaveFocus()
    })
  })

  it('says why an image could not be recycled, and leaves it where it is', async () => {
    const user = userEvent.setup()
    renderApp('/library', [
      {
        path: SOURCES,
        respond: page([source({ id: 's1', display_name: 'beach.png' })]),
      },
      {
        method: 'DELETE',
        path: `${SOURCES}/s1`,
        ...apiError('SOURCE_BUSY', 'The source is being processed; cancel that first.', 409),
      },
      media,
    ])

    await user.click(
      await screen.findByRole('button', {
        name: 'Move beach.png to the recycle bin',
      }),
    )

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'being processed',
    )
    expect(screen.getByRole('img', { name: 'beach.png' })).toBeInTheDocument()
  })
})

describe('a batch of pictures', () => {
  const BATCH = '/api/v1/processing/batch'
  const counts = (over: Record<string, unknown> = {}) => ({
    pictures: 80,
    done: 12,
    active: 60,
    failed: 2,
    waiting: 6,
    as_of: '2026-01-01T00:00:00Z',
    batch: null,
    ...over,
  })

  /** An import the test lets through one file at a time. */
  function heldImports(kinds: string[]) {
    const waiting: Array<() => void> = []
    const added: ReturnType<typeof source>[] = []
    let asked = 0
    const handlers = [
      { path: SOURCES, respond: () => page([...added].reverse()) },
      media,
      {
        method: 'POST',
        path: `${SOURCES}/import`,
        respond: (call: { body: unknown }) =>
          new Promise<Reply>((resolve) => {
            const name = (call.body as { path: string }).path.split('\\').pop()!
            asked += 1
            const item = source({
              id: `s${asked}`,
              display_name: name,
              type: kinds[asked - 1] ?? 'IMAGE',
            })
            waiting.push(() => {
              added.push(item)
              resolve(new Reply(201, item))
            })
          }),
      },
      {
        method: 'POST',
        path: /\/api\/v1\/sources\/[^/]+\/process$/,
        status: 202,
        respond: run(),
      },
    ]
    const letThrough = async (n: number) => {
      await waitFor(() => expect(waiting.length).toBeGreaterThanOrEqual(n))
      waiting[n - 1]()
    }
    return { handlers, letThrough }
  }

  const processed = (calls: { method: string; path: string }[]) =>
    calls.filter((c) => c.method === 'POST' && c.path.endsWith('/process')).map((c) => c.path)

  /** A library that already holds 1,000 finished pictures and 2 failed ones, with nothing running. */
  const idle = (over: Record<string, unknown> = {}) =>
    counts({
      pictures: 1002,
      done: 1000,
      active: 0,
      failed: 2,
      waiting: 0,
      as_of: '2026-01-01T00:00:00Z',
      ...over,
    })

  it('says how many photos and videos the library holds, as the backend counted them', async () => {
    renderApp('/library', [
      { path: SOURCES, respond: page([source()], 'more') },
      media,
      { path: BATCH, respond: idle({ pictures: 1204, videos: 1 }) },
    ])

    expect(await screen.findByText('1,204')).toBeInTheDocument()
    expect(screen.getByText('photos, 1 video')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Library' })).toBeInTheDocument()
  })

  it('counts the videos when there are no photos', async () => {
    renderApp('/library', [
      { path: SOURCES, respond: page([source({ type: 'VIDEO' })]) },
      { path: BATCH, respond: idle({ pictures: 0, done: 0, failed: 0, videos: 3 }) },
    ])

    expect(await screen.findByText('3')).toBeInTheDocument()
    expect(screen.getByText('videos')).toBeInTheDocument()
  })

  it('looks for named people behind a page of unnamed ones', async () => {
    const face = { face_crop: crop('s1', 'ob1') }
    renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: '/api/v1/identities',
        respond: ({ query }) =>
          query.get('cursor')
            ? page([
                identity({
                  id: 'i9',
                  person: { id: 'p9', display_name: 'Ada', revision: 1 },
                  representative_observation: face,
                }),
              ])
            : page([identity({ id: 'i0', representative_observation: face })], 'next'),
      },
    ])

    const row = await screen.findByRole('list', { name: 'People in your library' })
    expect(within(row).getByRole('link', { name: 'Ada' })).toBeInTheDocument()
  })

  it('leads to the named people, a few of them, and never to one without a name or a face', async () => {
    const face = { face_crop: crop('s1', 'ob1') }
    renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: '/api/v1/identities',
        respond: page([
          identity({ id: 'i0', representative_observation: face }),
          identity({ id: 'i1', person: { id: 'p1', display_name: 'No face', revision: 1 } }),
          ...Array.from({ length: 7 }, (_, n) =>
            identity({
              id: `n${n}`,
              person: { id: `q${n}`, display_name: `Name ${n}`, revision: 1 },
              representative_observation: face,
            }),
          ),
        ]),
      },
    ])

    const row = await screen.findByRole('list', { name: 'People in your library' })
    expect(within(row).getAllByRole('link').map((link) => link.textContent)).toEqual(
      Array.from({ length: 6 }, (_, n) => `Name ${n}`),
    )
    expect(within(row).getByRole('link', { name: 'Name 0' })).toHaveAttribute('href', '/identities/n0')
  })

  it('shows no batch when nothing is running, only the failures and Process all', async () => {
    renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      { path: BATCH, respond: idle() },
    ])

    expect(await screen.findByRole('button', { name: 'Process all (2)' })).toBeInTheDocument()
    expect(screen.getByLabelText('Batch progress')).toHaveTextContent(/^2 failed$/)
    expect(screen.queryByText(/ of /)).toBeNull() // no stale "1000 of 1002 done"
    expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull()
  })

  it('counts this batch, not the library, from where the queue was last empty', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png'])
    let busy: Record<string, unknown> | null = null
    let ending: Record<string, number> | null = null
    const { calls, queryClient } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: BATCH,
        respond: (call) =>
          busy === null
            ? idle({ batch: ending })
            : counts({
                ...busy,
                pictures: 1080,
                done: 1012,
                active: 68,
                as_of: '2026-01-01T00:01:00Z',
                batch: call.query.get('since') === '2026-01-01T00:00:00Z' ? busy.batch : null,
              }),
      },
      { method: 'POST', path: `${SOURCES}/import`, respond: () => new Reply(201, source()) },
      {
        method: 'POST',
        path: /\/process$/,
        status: 202,
        respond: () => {
          busy = { batch: { total: 80, done: 12, failed: 0, active: 68 } }
          return run()
        },
      },
    ])
    await screen.findByRole('button', { name: 'Process all (2)' })

    await user.click(screen.getByRole('button', { name: 'Import photos and videos' }))

    expect(await screen.findByLabelText('Batch progress')).toHaveTextContent(/^12 of 80 done$/)
    expect(
      calls
        .filter((c) => c.path === BATCH)
        .at(-1)!
        .query.get('since'),
    ).toBe('2026-01-01T00:00:00Z')

    // more pictures join it: the total grows
    busy = { batch: { total: 90, done: 12, failed: 1, active: 77 } }
    await queryClient.invalidateQueries({ queryKey: ['sources'] })
    expect(await screen.findByLabelText('Batch progress')).toHaveTextContent(
      /^12 of 90 done · 1 failed$/,
    )

    // it ends: the reading that finds nothing running still says how it ended ...
    busy = null
    ending = { total: 90, done: 89, failed: 1, active: 0 }
    await queryClient.invalidateQueries({ queryKey: ['sources'] })
    expect(await screen.findByLabelText('Batch progress')).toHaveTextContent(
      /^89 of 90 done · 1 failed$/,
    )
    // ... and the next one starts afresh: no batch line is left behind
    ending = null
    await queryClient.invalidateQueries({ queryKey: ['sources'] })
    await waitFor(() =>
      expect(screen.getByLabelText('Batch progress')).toHaveTextContent(/^2 failed$/),
    )
  })

  it('does not take the queue for empty while Process all is part way through', async () => {
    const user = userEvent.setup()
    let release: () => void = () => undefined
    let asOf = '2026-01-01T00:00:00Z'
    const { calls, queryClient } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      { path: BATCH, respond: () => idle({ as_of: asOf }) },
      {
        method: 'POST',
        path: `${BATCH}/start`,
        status: 202,
        respond: () => new Promise<object>((resolve) => (release = () => resolve(idle()))),
      },
    ])
    await user.click(await screen.findByRole('button', { name: 'Process all (2)' }))

    asOf = '2026-01-01T00:09:00Z' // the queue looks empty between two of its pictures
    await queryClient.invalidateQueries({ queryKey: ['sources'] })
    release()
    asOf = '2026-01-01T00:10:00Z'
    await queryClient.invalidateQueries({ queryKey: ['sources'] })

    await waitFor(() => expect(calls.filter((c) => c.path === BATCH).length).toBeGreaterThan(2))
    const since = calls.filter((c) => c.path === BATCH).map((c) => c.query.get('since'))
    expect(since).not.toContain('2026-01-01T00:09:00Z') // the batch is still counted from before Process all began
    expect(since.at(-1)).toBe('2026-01-01T00:00:00Z')
  })

  it('keeps the newest idle time when an older reading arrives late', async () => {
    let reads = 0
    let late: () => void = () => undefined
    const { queryClient } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: BATCH,
        respond: () => {
          reads += 1
          if (reads === 2) {
            return new Promise<object>(
              (resolve) => (late = () => resolve(idle({ as_of: '2026-01-01T00:01:00Z' }))),
            )
          }
          return idle({ as_of: reads === 1 ? '2026-01-01T00:00:00Z' : '2026-01-01T00:02:00Z' })
        },
      },
    ])
    await waitFor(() => expect(useUi.getState().idleSince).toBe('2026-01-01T00:00:00Z'))

    void queryClient.invalidateQueries({ queryKey: ['sources'] }) // a reading that is held ...
    await waitFor(() => expect(reads).toBe(2))
    void queryClient.invalidateQueries({ queryKey: ['sources'] }) // ... and a newer one
    await waitFor(() => expect(useUi.getState().idleSince).toBe('2026-01-01T00:02:00Z'))
    late()
    await new Promise((resolve) => setTimeout(resolve, 50))

    expect(useUi.getState().idleSince).toBe('2026-01-01T00:02:00Z')
  })

  it('is still the same batch after leaving the screen and coming back', async () => {
    const user = userEvent.setup()
    let busy = false
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: BATCH,
        respond: (call) =>
          busy
            ? counts({
                as_of: '2026-01-01T00:01:00Z',
                batch:
                  call.query.get('since') === '2026-01-01T00:00:00Z'
                    ? { total: 80, done: 12, failed: 0, active: 68 }
                    : null,
              })
            : idle(),
      },
      { path: '/api/v1/identities', respond: page([]) },
      { path: '/api/v1/people', respond: page([]) },
    ])
    await screen.findByRole('button', { name: 'Process all (2)' })
    busy = true // (work began while this screen was open; its start was seen)
    await user.click(screen.getByRole('link', { name: 'People' }))
    await screen.findByRole('heading', { name: 'People' })
    await user.click(screen.getByRole('link', { name: 'Library' }))

    expect(await screen.findByLabelText('Batch progress')).toHaveTextContent(/^12 of 80 done$/)
    expect(
      calls
        .filter((c) => c.path === BATCH)
        .at(-1)!
        .query.get('since'),
    ).toBe('2026-01-01T00:00:00Z')
  })

  it('says how many are left, and invents no total, when the start of the batch is unknown', async () => {
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      { path: BATCH, respond: counts({ active: 68 }) }, // opened while busy: never seen idle
    ])

    expect(await screen.findByLabelText('Batch progress')).toHaveTextContent(/^68 left$/)
    expect(calls.filter((c) => c.path === BATCH).every((c) => !c.query.has('since'))).toBe(true)
  })

  it('starts each picture as it arrives, and never a video', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png', 'C:\\clip.mp4', 'C:\\b.png'])
    const held = heldImports(['IMAGE', 'VIDEO', 'IMAGE'])
    const { calls } = renderApp('/library', held.handlers)

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))
    await held.letThrough(1)

    // processing begins before the import has ended
    await waitFor(() => expect(processed(calls)).toEqual([`${SOURCES}/s1/process`]))
    expect(screen.getByRole('button', { name: 'Importing 1 of 3…' })).toBeDisabled()
    await held.letThrough(2)
    await held.letThrough(3)

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      /^Imported 2 images and 1 video\. .*press Process on the video/,
    )
    expect(processed(calls)).toEqual([`${SOURCES}/s1/process`, `${SOURCES}/s3/process`])
  })

  it('shows each card as its file arrives, not after the last one', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png', 'C:\\b.png'])
    const held = heldImports([])
    renderApp('/library', held.handlers)

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))
    await held.letThrough(1)

    expect(await screen.findByText('a.png')).toBeInTheDocument() // the second is still on its way
    expect(screen.queryByText('b.png')).toBeNull()
    await held.letThrough(2)
    expect(await screen.findByText('b.png')).toBeInTheDocument()
  })

  it('keeps importing, and still says how far, after the screen was left and came back', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png', 'C:\\b.png'])
    const held = heldImports([])
    const { calls } = renderApp('/library', [
      ...held.handlers,
      { path: '/api/v1/identities', respond: page([]) },
      { path: '/api/v1/people', respond: page([]) },
    ])
    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))
    await held.letThrough(1)
    await screen.findByText('a.png')

    await user.click(screen.getByRole('link', { name: 'People' }))
    await screen.findByRole('heading', { name: 'People' })
    await user.click(screen.getByRole('link', { name: 'Library' }))

    expect(await screen.findByRole('button', { name: 'Importing 1 of 2…' })).toBeDisabled()
    await held.letThrough(2)
    await waitFor(() => expect(processed(calls)).toHaveLength(2))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Import photos and videos' })).toBeEnabled())
  })

  it('tells how an import ended, even when it ended while another screen was open', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png'])
    const held = heldImports([])
    renderApp('/library', [
      ...held.handlers,
      { path: '/api/v1/identities', respond: page([]) },
      { path: '/api/v1/people', respond: page([]) },
    ])
    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))
    await user.click(screen.getByRole('link', { name: 'People' }))
    await screen.findByRole('heading', { name: 'People' })

    await held.letThrough(1) // the import ends here, away from the Library
    await waitFor(() => expect(useUi.getState().importRun).toBeNull())
    await user.click(screen.getByRole('link', { name: 'Library' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'Imported 1 image.',
    )
  })

  it('says when a picture was imported but could not be started, other than for want of models', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png'])
    renderApp('/library', [
      { path: SOURCES, respond: page([]) },
      media,
      { method: 'POST', path: `${SOURCES}/import`, respond: () => new Reply(201, source()) },
      {
        method: 'POST',
        path: /\/process$/,
        ...apiError('SOURCE_NOT_PROCESSABLE', 'The source cannot be processed now.', 409),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'Imported 1 image. 1 picture was not started. Use Process all to try again.',
    )
  })

  it('does not call a picture "not started" when it is already queued', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png'])
    renderApp('/library', [
      { path: SOURCES, respond: page([]) },
      media,
      { method: 'POST', path: `${SOURCES}/import`, respond: () => new Reply(201, source()) },
      {
        method: 'POST',
        path: /\/process$/,
        ...apiError('SOURCE_BUSY', 'The source is being processed; cancel that first.', 409),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      /^Imported 1 image\.$/,
    )
  })

  it('stops: cancels what is queued and imports no further file', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png', 'C:\\b.png', 'C:\\c.png'])
    const held = heldImports([])
    const { calls } = renderApp('/library', [
      ...held.handlers,
      { path: BATCH, respond: counts({ active: 1 }) },
      {
        method: 'POST',
        path: `${BATCH}/stop`,
        status: 202,
        respond: counts({ active: 0 }),
      },
    ])
    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))
    await held.letThrough(1)
    await screen.findByText('a.png')

    await user.click(await screen.findByRole('button', { name: 'Stop' }))
    await held.letThrough(2) // the file in hand still arrives, safely

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      /Imported 2 images\. Stopped: 1 file was not imported\./,
    )
    expect(calls.filter((c) => c.path === `${SOURCES}/import`)).toHaveLength(2)
    expect(calls.filter((c) => c.path === `${BATCH}/stop`).length).toBeGreaterThanOrEqual(1)
    expect(processed(calls)).toEqual([`${SOURCES}/s1/process`]) // none after the click
  })

  it('leaves focus where it is while Stop stays', async () => {
    let reading = 0
    const { queryClient } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      // (each reading differs a little, so the screen really does draw again)
      { path: BATCH, respond: () => counts({ active: 3, failed: 2 + reading++ }) },
    ])
    const stop = await screen.findByRole('button', { name: 'Stop' })
    stop.focus()

    await queryClient.invalidateQueries({ queryKey: ['sources'] }) // the screen draws again

    expect(screen.getByRole('button', { name: 'Stop' })).toHaveFocus()
  })

  it('stops queued pictures when nothing is being imported', async () => {
    const user = userEvent.setup()
    let stopped = false
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      { path: BATCH, respond: () => counts({ active: stopped ? 0 : 3 }) },
      {
        method: 'POST',
        path: `${BATCH}/stop`,
        status: 202,
        respond: () => {
          stopped = true
          return counts({ active: 0 })
        },
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Stop' }))

    expect(await screen.findByRole('status', { name: 'Library notice' })).toHaveTextContent(
      'Stopped. Pictures already finished are kept.',
    )
    expect(calls.filter((c) => c.path === `${BATCH}/stop`)).toHaveLength(1)
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull())
    expect(screen.getByRole('heading', { name: 'Library' })).toHaveFocus()
  })

  it('offers Process all for the leftovers and queues them with one request', async () => {
    const user = userEvent.setup()
    let started = false
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: BATCH,
        respond: () => (started ? counts({ failed: 0, waiting: 0 }) : counts()),
      },
      {
        method: 'POST',
        path: `${BATCH}/start`,
        status: 202,
        respond: () => {
          started = true
          return counts({ failed: 0, waiting: 0 })
        },
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Process all (8)' })) // 2 + 6

    await waitFor(() => expect(screen.queryByRole('button', { name: /Process all/ })).toBeNull())
    expect(calls.filter((c) => c.path === `${BATCH}/start`)).toHaveLength(1)
    // the button the keyboard was on is gone: focus goes to the page heading, not to nowhere
    expect(screen.getByRole('heading', { name: 'Library' })).toHaveFocus()
  })

  it('offers no Process all when nothing is left over, and no Stop when nothing is queued', async () => {
    renderApp('/library', [
      { path: SOURCES, respond: page([source()]) },
      media,
      {
        path: BATCH,
        respond: counts({ done: 80, active: 0, failed: 0, waiting: 0 }),
      },
    ])

    await screen.findByText('beach.png')

    expect(screen.queryByRole('button', { name: /Process all/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull()
  })

  it('imports anyway when processing is not available, and says so once', async () => {
    const user = userEvent.setup()
    chooseImages.mockResolvedValue(['C:\\a.png', 'C:\\b.png', 'C:\\c.png'])
    let n = 0
    const { calls } = renderApp('/library', [
      { path: SOURCES, respond: page([]) },
      media,
      {
        method: 'POST',
        path: `${SOURCES}/import`,
        respond: () => new Reply(201, source({ id: `s${++n}` })),
      },
      {
        method: 'POST',
        path: /\/process$/,
        ...apiError('PROCESSING_UNAVAILABLE', 'No processing configuration is available.', 503),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Import photos and videos' }))

    const notice = await screen.findByRole('status', {
      name: 'Library notice',
    })
    expect(notice.textContent).toMatch(/^Imported 3 images\./)
    expect(notice.textContent?.match(/not available/g)).toHaveLength(1) // said once
    expect(processed(calls)).toHaveLength(1) // asked once, not three times
  })
})
