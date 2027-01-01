import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { failure, page, renderApp, type Handler } from '@/test/harness'
import { crop, occurrence } from '@/test/fixtures'
import { dayRange, failureMessage, sessionLabel } from './session'

const CAMERAS = '/api/v1/cameras'

const off = {
  state: null,
  job_id: null,
  frames: 0,
  dropped: 0,
  open_encounters: 0,
  encounters: 0,
  failure_code: null,
  dark: false,
}

const camera = (over: Record<string, unknown> = {}) => ({
  id: 'c1',
  display_name: 'Front door',
  device_name: 'Integrated Camera',
  device_path: '@device_pnp_1',
  session: off,
  ...over,
})

const devices = [{ name: 'Integrated Camera', path: '@device_pnp_1' }]

const running = {
  ...off,
  state: 'RUNNING',
  frames: 40,
  dropped: 3,
  open_encounters: 1,
  encounters: 2,
}

beforeEach(() => {
  vi.stubGlobal(
    'URL',
    Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} }),
  )
})
afterEach(() => vi.unstubAllGlobals())

describe('a camera that gives only black', () => {
  it('says so in words a person can act on, and only while it runs', () => {
    expect(sessionLabel({ ...running, dark: true })).toMatch(/picture is black.*privacy shutter/)
    expect(sessionLabel(running)).toMatch(/^On: 1 in view/)
    expect(sessionLabel(off)).toBe('Off')
  })
})

describe('cameras', () => {
  it('offers an explicit retry when video and camera support is unavailable', async () => {
    let ready = false
    const { calls } = renderApp('/cameras', [
      { path: CAMERAS, respond: [] },
      {
        path: `${CAMERAS}/devices`,
        respond: () =>
          ready ? [] : failure(503, 'MEDIA_TOOLS_UNAVAILABLE', 'Video support is unavailable.'),
      },
      {
        method: 'POST',
        path: '/api/v1/runtime/ffmpeg/retry',
        respond: () => {
          ready = true
          return { available: true }
        },
      },
    ])
    await userEvent.click(
      await screen.findByRole('button', { name: 'Retry video and camera support' }),
    )
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Retry video and camera support' })).toBeNull(),
    )
    expect(
      calls.some((call) => call.path === '/api/v1/runtime/ffmpeg/retry' && call.method === 'POST'),
    ).toBe(true)
  })

  it('adds a camera the computer offers', async () => {
    const { calls } = renderApp('/cameras', [
      { path: CAMERAS, respond: [] },
      {
        path: `${CAMERAS}/devices`,
        respond: [{ name: 'Integrated Camera', path: '@device_pnp_1' }],
      },
      { method: 'POST', path: CAMERAS, respond: camera() },
    ])

    expect(await screen.findByText('No camera yet. Add one below.')).toBeInTheDocument()
    const form = screen.getByRole('form', { name: 'Add a camera' })
    await userEvent.selectOptions(
      within(form).getByRole('combobox'),
      await within(form).findByRole('option', { name: 'Integrated Camera' }),
    )
    await userEvent.type(within(form).getByRole('textbox', { name: 'Name' }), 'Front door')
    await userEvent.click(within(form).getByRole('button', { name: 'Add camera' }))

    const posted = calls.find((call) => call.method === 'POST' && call.path === CAMERAS)
    expect(posted?.body).toEqual({
      display_name: 'Front door',
      device_name: 'Integrated Camera',
      device_path: '@device_pnp_1',
    })
  })

  it('shows a camera that is not connected before Start, and is ready once it is plugged in', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let plugged = false
      renderApp('/cameras', [
        { path: CAMERAS, respond: [camera()] },
        { path: `${CAMERAS}/devices`, respond: () => (plugged ? devices : []) },
      ])
      const card = await screen.findByRole('article', { name: 'Front door' })
      const start = within(card).getByRole('button', { name: 'Start' })
      expect(await within(card).findByText(/^Not connected/)).toBeInTheDocument()
      expect(start).toBeDisabled()
      expect(within(card).getByRole('button', { name: 'Search with this camera' })).toBeDisabled()

      plugged = true
      await act(() => vi.advanceTimersByTimeAsync(6000))
      await waitFor(() => expect(start).toBeEnabled())
      expect(within(card).getByRole('status')).toHaveTextContent('Off')

      plugged = false // and unplugged again, while it is off
      await act(() => vi.advanceTimersByTimeAsync(6000))
      await waitFor(() => expect(start).toBeDisabled())
    } finally {
      vi.useRealTimers()
    }
  })

  it('offers a first camera plugged in while the page is open', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let plugged = false
      renderApp('/cameras', [
        { path: CAMERAS, respond: [] },
        { path: `${CAMERAS}/devices`, respond: () => (plugged ? devices : []) },
      ])
      await screen.findByRole('option', { name: 'No camera found' })
      plugged = true
      await act(() => vi.advanceTimersByTimeAsync(6000))
      expect(await screen.findByRole('option', { name: 'Integrated Camera' })).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('offers a second camera plugged in while the first is on', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let listed = devices
      renderApp('/cameras', [
        { path: CAMERAS, respond: [camera({ session: { ...camera().session, state: 'RUNNING' } })] },
        { path: `${CAMERAS}/devices`, respond: () => listed },
      ])
      await screen.findByRole('option', { name: 'Integrated Camera' })
      listed = [...devices, { name: 'USB Camera', path: '@device_pnp_2' }]
      await act(() => vi.advanceTimersByTimeAsync(6000))
      expect(await screen.findByRole('option', { name: 'USB Camera' })).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('finds a camera saved by name only when the computer now gives its path', async () => {
    renderApp('/cameras', [
      { path: CAMERAS, respond: [camera({ device_name: 'Integrated Camera', device_path: null })] },
      { path: `${CAMERAS}/devices`, respond: devices },
    ])
    await screen.findByRole('option', { name: 'Integrated Camera' })
    expect(screen.getByRole('button', { name: 'Start' })).toBeEnabled()
  })

  it('does not call a camera missing while the list of cameras is unknown', async () => {
    renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: failure(503, 'CAMERA_DISCONNECTED', 'No list.') },
    ])
    await screen.findByText(/could not be listed/)
    expect(screen.queryByRole('option', { name: 'No camera found' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Start' })).toBeEnabled()
  })

  it('starts a camera and shows that it is on, on every screen', async () => {
    let session: Record<string, unknown> = off
    const { calls } = renderApp('/cameras', [
      { path: CAMERAS, respond: () => [camera({ session })] },
      { path: `${CAMERAS}/devices`, respond: devices },
      {
        method: 'POST',
        path: `${CAMERAS}/c1/start`,
        respond: () => {
          session = running
          return running
        },
      },
      { path: `${CAMERAS}/c1/preview`, respond: 'jpeg' },
    ])

    const card = await screen.findByRole('article', { name: 'Front door' })
    expect(within(card).getByRole('status')).toHaveTextContent('Off')
    expect(screen.queryByRole('status', { name: 'Camera on' })).not.toBeInTheDocument()

    await userEvent.click(within(card).getByRole('button', { name: 'Start' }))

    expect(await screen.findByRole('status', { name: 'Camera on' })).toHaveTextContent(
      'Camera on: Front door',
    )
    expect(within(card).getByRole('status', { name: 'Front door status' })).toHaveTextContent(
      'On: 1 in view, 2 recorded, 3 frames skipped',
    )
    expect(
      await within(card).findByRole('img', { name: 'What Front door sees now' }),
    ).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Stop' })).toBeInTheDocument()
    expect(within(card).queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument()
    expect(calls.some((call) => call.path === `${CAMERAS}/c1/start`)).toBe(true)
  })

  it('shows and clears the exact camera search crop', async () => {
    const revoke = vi.spyOn(URL, 'revokeObjectURL')
    const { calls, queryClient } = renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
      { method: 'POST', path: `${CAMERAS}/c1/search`, respond: {
        faces: [{ index: 0, bounding_box: { x: 0, y: 0, width: 1, height: 1 }, detection_score: .9, status: 'UNKNOWN', reason: 'x', identity_answer: null, possible_people: [], retrieval_complete: true }],
        ranking: { plan: 'FACE_QUERY', policy_version: 'v', similarity: 'x' },
        crops: [{ index: 0, status: 'available', data_base64: 'YWJj', mime_type: 'image/jpeg', placement: { x: 0, y: 0, width: 1, height: 1 } }],
      } },
    ])
    await userEvent.click(await screen.findByRole('button', { name: 'Search with this camera' }))
    expect(await screen.findByRole('img', { name: 'Face 1' })).toBeInTheDocument()
    expect(calls.find((call) => call.path.endsWith('/c1/search'))?.query.get('include_crops')).toBe('true')
    await act(() => queryClient.invalidateQueries({ queryKey: ['search'] }))
    await waitFor(() => expect(screen.queryByRole('img', { name: 'Face 1' })).toBeNull())
    expect(revoke).toHaveBeenCalledWith('blob:x')
    await userEvent.click(screen.getByRole('button', { name: 'Search with this camera' }))
    expect(await screen.findByRole('img', { name: 'Face 1' })).toBeInTheDocument()
    await act(() => queryClient.invalidateQueries({ queryKey: ['search'] }))
    await waitFor(() => expect(screen.queryByRole('img', { name: 'Face 1' })).toBeNull())
    await userEvent.click(screen.getByRole('button', { name: 'Search with this camera' }))
    expect(await screen.findByRole('img', { name: 'Face 1' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Clear results' }))
    await waitFor(() => expect(screen.queryByRole('img', { name: 'Face 1' })).toBeNull())
  })

  it('discards a camera search that finishes after an invalidation', async () => {
    let finish!: (value: { faces: never[]; ranking: { plan: string; policy_version: string; similarity: string } }) => void
    const pending = new Promise<{ faces: never[]; ranking: { plan: string; policy_version: string; similarity: string } }>((resolve) => { finish = resolve })
    const { queryClient } = renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
      { method: 'POST', path: `${CAMERAS}/c1/search`, respond: () => pending },
    ])
    await userEvent.click(await screen.findByRole('button', { name: 'Search with this camera' }))
    await act(() => queryClient.invalidateQueries({ queryKey: ['search'] }))
    await act(async () => finish({ faces: [], ranking: { plan: 'p', policy_version: 'v', similarity: 'cosine' } }))
    expect(screen.queryByRole('region', { name: 'Who Front door sees' })).toBeNull()
  })

  it('says why a session ended, in words a person can act on', async () => {
    renderApp('/cameras', [
      {
        path: CAMERAS,
        respond: [camera({ session: { ...off, state: 'FAILED', failure_code: 'CAMERA_IN_USE' } })],
      },
      { path: `${CAMERAS}/devices`, respond: devices },
    ])

    expect(await screen.findByRole('status', { name: 'Front door status' })).toHaveTextContent(
      'Another program is using the camera.',
    )
  })

  it('shows a refused start', async () => {
    renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
      {
        method: 'POST',
        path: `${CAMERAS}/c1/start`,
        respond: () => failure(409, 'CAMERA_BUSY', 'A camera session is running; stop it first.'),
      },
    ])

    await userEvent.click(await screen.findByRole('button', { name: 'Start' }))

    expect(await screen.findByRole('status', { name: 'Cameras notice' })).toHaveTextContent(
      'A camera session is running; stop it first.',
    )
  })

  it('removes a camera with its history only after asking', async () => {
    const { calls } = renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
      { method: 'DELETE', path: `${CAMERAS}/c1`, respond: null, status: 204 },
    ])

    await userEvent.click(await screen.findByRole('button', { name: 'Remove with its history' }))
    expect(screen.getByText(/delete everything it recorded for good/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Keep it' })).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))

    const removed = calls.find((call) => call.method === 'DELETE')
    expect(removed?.query.get('history')).toBe('true')
    expect(await screen.findByRole('status', { name: 'Cameras notice' })).toHaveTextContent(
      'Front door and everything it recorded were deleted.',
    )
  })

  it('keeps a camera when the question is answered no', async () => {
    const { calls } = renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
    ])

    const remove = await screen.findByRole('button', { name: 'Remove' })
    await userEvent.click(remove)
    await userEvent.keyboard('{Escape}')

    expect(screen.getByRole('button', { name: 'Remove' })).toHaveFocus()
    expect(calls.some((call) => call.method === 'DELETE')).toBe(false)
  })
})

describe('camera history', () => {
  const at = new Date(2026, 10, 12, 9, 30).getTime()
  const visit = occurrence({
    id: 'v1',
    source_id: 'c1',
    kind: 'TRACK',
    start_ms: at,
    end_ms: at + 60_000,
    person: { id: 'p1', display_name: 'Ada' },
  })
  const unknown = {
    representation_id: 'r9',
    observation_id: 'ob9',
    bounding_box: { x: 0.25, y: 0.25, width: 0.5, height: 0.5 },
    likely: [],
    seen_at_ms: at + 120_000,
  }

  const history = (over: Handler[] = []): Handler[] => [
    { path: CAMERAS, respond: [camera()] },
    { path: '/api/v1/sources/c1/occurrences', respond: page([visit]) },
    { path: '/api/v1/sources/c1/unresolved-faces', respond: { items: [unknown] } },
    { path: /\/crop$/, respond: 'jpeg' },
    ...over,
  ]

  it('shows who the camera saw, by day, with the faces it kept', async () => {
    renderApp('/cameras/c1', history())

    const day = await screen.findByRole('region', {
      name: new Date(at).toLocaleDateString(undefined, {
        weekday: 'long',
        year: 'numeric',
        month: 'long',
        day: 'numeric',
      }),
    })
    expect(within(day).getByRole('link', { name: 'Ada' })).toHaveAttribute('href', '/identities/i1')
    expect(within(day).getByText('Not recognised')).toBeInTheDocument()
    expect(await within(day).findByRole('img', { name: "Ada's face" })).toBeInTheDocument()
  })

  it('lets a face the camera did not recognise be filed under a new person', async () => {
    const { calls } = renderApp(
      '/cameras/c1',
      history([
        {
          method: 'POST',
          path: '/api/v1/representations/r9/resolve',
          respond: { identity_id: 'i9' },
        },
      ]),
    )

    expect(
      await screen.findByRole('img', { name: /An unrecognised face at/ }),
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'This is someone new' }))

    await waitFor(() =>
      expect(calls.find((call) => call.path.endsWith('/r9/resolve'))?.body).toEqual({
        identity_id: null,
      }),
    )
  })

  it('deletes a day, after asking', async () => {
    const { calls, queryClient } = renderApp(
      '/cameras/c1',
      history([
        {
          method: 'POST',
          path: `${CAMERAS}/c1/history/delete`,
          respond: { faces: 4, encounters: 1, complete: true },
        },
      ]),
    )

    await screen.findByRole('button', { name: 'Delete this day' })
    queryClient.setQueryData(['media', '/api/v1/cameras/c1/faces/ob1/crop'], new Blob(['face']))
    await userEvent.click(screen.getByRole('button', { name: 'Delete this day' }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))

    const deleted = calls.find((call) => call.path.endsWith('/history/delete'))
    expect(deleted?.body).toEqual(dayRange(at))
    expect(await screen.findByRole('status', { name: 'History notice' })).toHaveTextContent(
      'Deleted for good.',
    )
    expect(queryClient.getQueryData(['media', '/api/v1/cameras/c1/faces/ob1/crop'])).toBeUndefined()
  })

  it('hides a deleted camera crop even if history cannot be refreshed', async () => {
    let deleted = false
    renderApp('/cameras/c1', [
      { path: CAMERAS, respond: [camera()] },
      { path: '/api/v1/sources/c1/occurrences', respond: () => deleted ? failure(500, 'DOWN', 'down') : page([visit]) },
      { path: '/api/v1/sources/c1/unresolved-faces', respond: { items: [] } },
      { path: /\/crop$/, respond: () => deleted ? failure(404, 'MEDIA_NOT_FOUND', 'gone') : 'jpeg' },
      { method: 'POST', path: `${CAMERAS}/c1/history/delete`, respond: () => {
        deleted = true
        return { faces: 1, encounters: 1, complete: true }
      } },
    ])

    expect(await screen.findByRole('img', { name: "Ada's face" })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete this day' }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))
    expect(await screen.findByRole('status', { name: 'History notice' })).toHaveTextContent('Deleted for good.')
    await waitFor(() => expect(screen.queryByRole('img', { name: "Ada's face" })).toBeNull())
  })

  it('keeps other visits visible when one camera face is deleted', async () => {
    let deleted = false
    const other = occurrence({
      id: 'v2', source_id: 'c1', kind: 'TRACK', start_ms: at + 60_000, end_ms: at + 60_000,
      person: { id: 'p2', display_name: 'Ben' },
      representative_observation: { id: 'ob2', source_id: 'c1', bounding_box: { x: 0, y: 0, width: 1, height: 1 }, face_crop: crop('c1', 'ob2') },
    })
    renderApp('/cameras/c1', [
      { path: CAMERAS, respond: [camera()] },
      { path: '/api/v1/sources/c1/occurrences', respond: () => page(deleted ? [other] : [visit, other]) },
      { path: '/api/v1/sources/c1/unresolved-faces', respond: { items: [] } },
      { path: /\/faces\/ob1\/crop$/, respond: () => deleted ? failure(404, 'MEDIA_NOT_FOUND', 'gone') : 'jpeg' },
      { path: /\/faces\/ob2\/crop$/, respond: 'jpeg' },
      { method: 'POST', path: `${CAMERAS}/c1/history/delete`, respond: () => {
        deleted = true
        return { faces: 1, encounters: 1, complete: true }
      } },
    ])

    expect(await screen.findByRole('img', { name: "Ada's face" })).toBeInTheDocument()
    expect(await screen.findByRole('img', { name: "Ben's face" })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: /Select Ada/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete selected (1)' }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))
    await waitFor(() => expect(screen.queryByRole('img', { name: "Ada's face" })).toBeNull())
    expect(await screen.findByRole('img', { name: "Ben's face" })).toBeInTheDocument()
  })

  it('deletes the visits selected', async () => {
    const { calls } = renderApp(
      '/cameras/c1',
      history([
        {
          method: 'POST',
          path: `${CAMERAS}/c1/history/delete`,
          respond: { faces: 3, encounters: 1, complete: false },
        },
      ]),
    )

    const deleteSelected = await screen.findByRole('button', { name: 'Delete selected (0)' })
    expect(deleteSelected).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Delete selected (1)' }))
    expect(calls.some((call) => call.path.endsWith('/history/delete'))).toBe(false) // asked first
    expect(screen.getByText(/Delete the 1 selected visit for good/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))

    const deleted = calls.find((call) => call.path.endsWith('/history/delete'))
    expect(deleted?.body).toEqual({ occurrence_ids: ['v1'] })
    expect(await screen.findByRole('status', { name: 'History notice' })).toHaveTextContent(
      'could not finish yet',
    )
  })

  it('says so when nothing was recorded', async () => {
    renderApp('/cameras/c1', [
      { path: CAMERAS, respond: [camera()] },
      { path: '/api/v1/sources/c1/occurrences', respond: page([]) },
      { path: '/api/v1/sources/c1/unresolved-faces', respond: { items: [] } },
    ])

    expect(await screen.findByText('Nothing recorded.')).toBeInTheDocument()
  })
})

describe('session words', () => {
  it('names every state', () => {
    expect(sessionLabel({ ...off, state: 'STARTING' })).toBe('Starting…')
    expect(sessionLabel({ ...off, state: 'RECONNECTING' })).toBe('Reconnecting to the camera…')
    expect(sessionLabel({ ...off, state: 'STOPPED' })).toBe('Off')
    expect(failureMessage('CAMERA_ACCESS_DENIED')).toContain('Let desktop apps access your camera')
    expect(failureMessage('CAMERA_CANNOT_OPEN')).toContain('could not be opened')
    expect(failureMessage('CAMERA_DISCONNECTED')).toContain('privacy shutter')
    expect(failureMessage('RuntimeError')).toBe(
      'The camera session stopped unexpectedly (RuntimeError).',
    )
    expect(failureMessage(null)).toBe('The camera session stopped unexpectedly.')
  })
})

describe('search with a camera', () => {
  it('shows who is in front of the camera now', async () => {
    renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
      {
        method: 'POST',
        path: `${CAMERAS}/c1/search`,
        respond: {
          faces: [
            {
              index: 0,
              bounding_box: { x: 0.2, y: 0.2, width: 0.3, height: 0.3 },
              detection_score: 0.9,
              status: 'UNKNOWN',
              reason: 'NO_CANDIDATE',
              identity_answer: null,
              possible_people: [],
              retrieval_complete: true,
            },
          ],
          ranking: { plan: 'p', policy_version: 'v', similarity: 'cosine' },
        },
      },
    ])

    await userEvent.click(await screen.findByRole('button', { name: 'Search with this camera' }))

    const answer = await screen.findByRole('region', { name: 'Who Front door sees' })
    expect(
      within(answer).getByText('No one in your library resembles this face.'),
    ).toBeInTheDocument()
  })

  it('says when no face is in front of the camera, and when the camera gives no picture', async () => {
    let fail = false
    renderApp('/cameras', [
      { path: CAMERAS, respond: [camera()] },
      { path: `${CAMERAS}/devices`, respond: devices },
      {
        method: 'POST',
        path: `${CAMERAS}/c1/search`,
        respond: () =>
          fail
            ? failure(409, 'CAMERA_IN_USE', 'Another program is using the camera.')
            : { faces: [], ranking: { plan: 'p', policy_version: 'v', similarity: 'cosine' } },
      },
    ])

    await userEvent.click(await screen.findByRole('button', { name: 'Search with this camera' }))
    expect(await screen.findByText('No face in front of the camera.')).toBeInTheDocument()
    fail = true
    await userEvent.click(screen.getByRole('button', { name: 'Search with this camera' }))
    expect(await screen.findByRole('status', { name: 'Cameras notice' })).toHaveTextContent(
      'Another program is using the camera.',
    )
  })
})
