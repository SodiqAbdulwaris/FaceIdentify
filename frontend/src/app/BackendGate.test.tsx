import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { BackendStatus, LibraryChoice } from '@/native/backend'
import { BackendGate } from './BackendGate'

const status = vi.hoisted(() => ({ current: { state: 'starting' } as unknown }))
const libraryDialog = vi.hoisted(() => vi.fn<() => Promise<LibraryChoice | null>>())
const restart = vi.hoisted(() => vi.fn<() => Promise<void>>())
const keepPicked = vi.hoisted(() => vi.fn<() => Promise<string>>())
vi.mock('@/native/backend', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/native/backend')>()),
  backendStatus: vi.fn(async () => status.current as BackendStatus),
  chooseLibrary: libraryDialog,
  keepPickedLibrary: keepPicked,
  libraryRoot: async () => 'C:\\pictures\\FaceIdentify',
  restartApp: restart,
  inShell: () => true,
}))

const connection = {
  base_url: 'http://127.0.0.1:5000',
  events_url: 'ws://127.0.0.1:5000/api/v1/events',
  token: 'tok',
  protocol: 'faceidentify.v1',
}

class QuietSocket {
  onopen = null
  onmessage = null
  onclose = null
  onerror = null
  close() {}
}

function readinessIs(
  ...bodies: Array<
    { state: string; failure?: string; capabilities?: Record<string, string> } | 'down'
  >
) {
  const queue = [...bodies]
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      const next = queue.length > 1 ? queue.shift()! : queue[0]
      if (next === 'down') throw new TypeError('connection refused')
      return new Response(JSON.stringify(next), { status: 200 })
    }),
  )
}

function renderGate() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <BackendGate>
        <p>the library</p>
      </BackendGate>
    </QueryClientProvider>,
  )
}

describe('BackendGate', () => {
  beforeEach(() => {
    libraryDialog.mockReset()
    keepPicked.mockReset()
    restart.mockReset()
    vi.stubGlobal('WebSocket', QuietSocket)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('says the app is starting while the shell has not yet started the backend', async () => {
    status.current = { state: 'starting' }

    renderGate()

    expect(
      await screen.findByRole('heading', { name: 'Starting FaceIdentify…' }),
    ).toBeInTheDocument()
    expect(screen.queryByText('the library')).toBeNull()
  })

  it('shows why the backend could not start', async () => {
    status.current = { state: 'failed', error: 'the backend stopped while starting (exit code 3)' }

    renderGate()

    expect(
      await screen.findByRole('heading', { name: 'FaceIdentify could not start' }),
    ).toBeInTheDocument()
    expect(screen.getByText(/exit code 3/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(restart).toHaveBeenCalledOnce()
  })

  it('says that the library folder is gone, and never restarts while another is being chosen', async () => {
    status.current = { state: 'library_missing' }
    let pick: (choice: LibraryChoice | null) => void = () => {}
    libraryDialog.mockReturnValueOnce(new Promise((done) => (pick = done)))

    renderGate()

    expect(
      await screen.findByRole('heading', { name: 'Your library folder cannot be found' }),
    ).toBeInTheDocument()
    expect(await screen.findByText('C:\\pictures\\FaceIdentify')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Choose another library folder' }))
    expect(screen.getByRole('button', { name: 'Try again' })).toBeDisabled()
    pick(null)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled())
  })

  it('waits while the library opens, then shows the app', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'INITIALIZING' }, { state: 'READY' })

    renderGate()

    expect(
      await screen.findByRole('heading', { name: 'Opening your library…' }),
    ).toBeInTheDocument()
    expect(await screen.findByText('the library', {}, { timeout: 3000 })).toBeInTheDocument()
  })

  it('uses the library when it is degraded but serving', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'DEGRADED' })

    renderGate()

    expect(await screen.findByText('the library')).toBeInTheDocument()
  })

  it('points to the setup when the models or the recognition mode are not in place yet', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'READY', capabilities: { runtime_package: 'UNAVAILABLE' } })

    renderGate()

    expect(await screen.findByText('the library')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Finish setting it up' })).toHaveAttribute(
      'href',
      '#/setup',
    )
  })

  it('says nothing about setup when everything is in place', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({
      state: 'READY',
      capabilities: { runtime_package: 'READY', processing_policy: 'READY' },
    })

    renderGate()

    expect(await screen.findByText('the library')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Finish setting it up' })).toBeNull()
  })

  it('keeps trying while the backend is not yet answering', async () => {
    status.current = { state: 'ready', connection }
    readinessIs('down', { state: 'READY' })

    renderGate()

    expect(await screen.findByText('the library', {}, { timeout: 3000 })).toBeInTheDocument()
  })

  it.each([
    ['LibraryLockedError', 'Your library is already open', /Close it, then try again/],
    ['InvalidLibraryRootError', 'This folder cannot be used for the library', /^Choose another folder for it/],
    ['DatabaseNewerThanApplicationError', 'This library needs a newer FaceIdentify', /not changed it/],
    ['ForeignDatabaseError', 'This folder is not a FaceIdentify library', /another program/],
    ['OperationalError', 'Your library could not be opened', /the reason is: OperationalError/],
  ])('says what is wrong with the library and what to do: %s', async (failure, title, detail) => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'FAILED', failure })

    renderGate()

    expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument()
    expect(screen.getByText(detail)).toBeInTheDocument()
    expect(await screen.findByText('C:\\pictures\\FaceIdentify')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Choose another library folder' })).toBeEnabled()
    expect(screen.queryByText('the library')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(restart).toHaveBeenCalledOnce()
  })

  it('offers a different library when development and real profiles do not match', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'FAILED', failure: 'LibraryProfileMismatchError' })
    libraryDialog.mockResolvedValueOnce({ library_root: 'C:\\another-library', in_onedrive: false })

    renderGate()
    expect(
      await screen.findByRole('heading', { name: /different app profile/ }),
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Choose another library folder' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Restart FaceIdentify')
    expect(screen.getByRole('status')).toHaveTextContent('FACEIDENTIFY_LIBRARY_ROOT')
    await userEvent.click(screen.getByRole('button', { name: 'Restart FaceIdentify' }))
    expect(restart).toHaveBeenCalledOnce()
    expect(libraryDialog).toHaveBeenCalledOnce()
  })

  it('asks before saving a different library folder that is inside OneDrive', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'FAILED', failure: 'LibraryProfileMismatchError' })
    libraryDialog.mockResolvedValueOnce({ library_root: 'C:\\OneDrive\\library', in_onedrive: true })
    keepPicked.mockResolvedValueOnce('C:\\OneDrive\\library')

    renderGate()
    const opener = await screen.findByRole('button', { name: 'Choose another library folder' })
    await userEvent.click(opener)
    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    expect(keepPicked).not.toHaveBeenCalled()

    await userEvent.click(within(warning).getByRole('button', { name: 'Use it anyway' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Restart FaceIdentify')
    await waitFor(() => expect(opener).toHaveFocus())
  })

  it('keeps the existing library choice on cancellation and reports dialog errors', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'FAILED', failure: 'LibraryProfileMismatchError' })
    libraryDialog.mockResolvedValueOnce(null).mockRejectedValueOnce(new Error('dialog failed'))

    renderGate()
    const button = await screen.findByRole('button', { name: 'Choose another library folder' })
    await userEvent.click(button)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    await userEvent.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be saved')
  })

  it('sends the launch token when it asks the backend whether it is ready', async () => {
    status.current = { state: 'ready', connection }
    readinessIs({ state: 'READY' })

    renderGate()
    await screen.findByText('the library')

    const call = vi.mocked(fetch).mock.calls[0]
    const headers = call[1]?.headers as Record<string, string>
    expect(call[0]).toBe('http://127.0.0.1:5000/readiness')
    expect(headers.Authorization).toBe('Bearer tok')
  })
})
