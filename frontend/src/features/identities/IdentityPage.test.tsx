import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, page, renderApp } from '@/test/harness'
import { identity, occurrence } from '@/test/fixtures'

const PERSON = '/api/v1/identities/i1'
const media = { path: /\/media$/, respond: 'bytes' }

describe('a person', () => {
  it('shows how often they appear and every image they appear in, each a way to that image', async () => {
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ occurrence_count: 2, source_count: 2 }) },
      {
        path: `${PERSON}/occurrences`,
        respond: page([
          occurrence({ id: 'o1', source_id: 's1', source_display_name: 'beach.png' }),
          occurrence({
            id: 'o2',
            source_id: 's2',
            source_display_name: 'party.jpg',
            representative_observation: null,
          }),
        ]),
      },
      media,
    ])

    expect(await screen.findByRole('heading', { name: 'Person I1' })).toBeInTheDocument()
    expect(screen.getByText(/Appears 2 times in 2 images, videos and cameras\./)).toBeInTheDocument()
    expect(screen.getByText(/Nobody has named this person yet\./)).toBeInTheDocument()
    const beach = await screen.findByRole('link', { name: /beach\.png/ })
    const party = screen.getByRole('link', { name: /party\.jpg/ })
    expect(beach).toHaveAttribute('href', '/library/source/s1')
    expect(party).toHaveAttribute('href', '/library/source/s2')
    expect(
      await within(beach).findByRole('img', { name: 'Person I1 in beach.png' }),
    ).toBeInTheDocument()
    expect(within(party).queryByRole('img')).toBeNull()
  })

  it('shows a camera visit with its kept face picture and leads to the camera, not to an image', async () => {
    const { calls } = renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ occurrence_count: 1, source_count: 1 }) },
      {
        path: `${PERSON}/occurrences`,
        respond: page([
          occurrence({
            id: 'o1',
            source_id: 'cam1',
            source_display_name: 'Front door',
            source_type: 'CAMERA',
            start_ms: 1_600_000_000_000,
            created_at: '2024-01-01T00:00:00Z',
            representative_observation: {
              id: 'ob1',
              source_id: 'cam1',
              bounding_box: { x: 0.2, y: 0.1, width: 0.4, height: 0.5 },
              face_crop: {
                id: 'a1',
                kind: 'FACE_CROP',
                url: '/api/v1/cameras/cam1/faces/ob1/crop',
                content_type: 'image/jpeg',
              },
            },
          }),
        ]),
      },
      { path: '/api/v1/cameras/cam1/faces/ob1/crop', respond: 'bytes' },
      media,
    ])

    const visit = await screen.findByRole('link', { name: /Camera: Front door/ })
    expect(visit).toHaveAttribute('href', '/cameras/cam1')
    expect(visit).toHaveTextContent(new Date(1_600_000_000_000).toLocaleString())
    expect(
      await within(visit).findByRole('img', { name: 'Person I1 in Front door' }),
    ).toBeInTheDocument()
    expect(calls.some((call) => call.path === '/api/v1/sources/cam1/media')).toBe(false)
  })

  it('shows a video appearance with its own face picture and its time in the video', async () => {
    const { calls } = renderApp('/identities/i1', [
      { path: PERSON, respond: identity() },
      {
        path: `${PERSON}/occurrences`,
        respond: page([
          occurrence({
            source_id: 'v1',
            source_display_name: 'Party',
            source_type: 'VIDEO',
            kind: 'TRACK',
            start_ms: 65_000,
            end_ms: 70_000,
            representative_observation: {
              id: 'ob1',
              source_id: 'v1',
              bounding_box: { x: 0.2, y: 0.1, width: 0.4, height: 0.5 },
              face_crop: {
                id: 'ob1',
                kind: 'FACE_CROP',
                url: '/api/v1/sources/v1/faces/ob1/crop',
                content_type: 'image/jpeg',
              },
            },
          }),
        ]),
      },
      { path: '/api/v1/sources/v1/faces/ob1/crop', respond: 'bytes' },
      media,
    ])

    const appearance = await screen.findByRole('link', { name: /Party/ })
    expect(appearance).toHaveAttribute('href', '/library/source/v1')
    expect(appearance).toHaveTextContent('at 1:05')
    expect(appearance).not.toHaveTextContent('Camera')
    expect(await within(appearance).findByRole('img')).toBeInTheDocument()
    expect(calls.some((call) => call.path.endsWith('/media'))).toBe(false) // never the whole video
  })

  it('says once, and one image, for a single appearance', async () => {
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity() },
      { path: `${PERSON}/occurrences`, respond: page([occurrence()]) },
      media,
    ])

    expect(await screen.findByText(/Appears once in 1 image, video or camera\./)).toBeInTheDocument()
  })

  it('pages through many appearances on request', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ occurrence_count: 2, source_count: 2 }) },
      {
        path: `${PERSON}/occurrences`,
        respond: (call) =>
          call.query.get('cursor') === 'more'
            ? page([occurrence({ id: 'o2', source_id: 's2', source_display_name: 'second.png' })])
            : page([occurrence({ id: 'o1', source_display_name: 'first.png' })], 'more'),
      },
      media,
    ])

    await user.click(await screen.findByRole('button', { name: 'Load more' }))

    expect(await screen.findByRole('link', { name: /second\.png/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /first\.png/ })).toBeInTheDocument()
    const cursors = calls
      .filter((c) => c.path.endsWith('/occurrences'))
      .map((c) => c.query.get('cursor'))
    expect(cursors).toEqual([null, 'more'])
  })

  it('says so when there are no appearances to show', async () => {
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ occurrence_count: 0, source_count: 0 }) },
      { path: `${PERSON}/occurrences`, respond: page([]) },
    ])

    expect(await screen.findByText('No appearances to show.')).toBeInTheDocument()
  })

  it('says when the person is not in the library, and when anything else goes wrong', async () => {
    const { unmount, calls } = renderApp('/identities/i1', [
      {
        path: PERSON,
        ...apiError('IDENTITY_NOT_FOUND', 'The requested identity could not be found.', 404),
      },
    ])
    expect(
      await screen.findByRole('heading', { name: 'This person is not in your library' }),
    ).toBeInTheDocument()
    expect(calls.some((c) => c.path.endsWith('/occurrences'))).toBe(false) // nothing to look up
    expect(screen.getByRole('link', { name: 'Back to people' })).toHaveAttribute(
      'href',
      '/identities',
    )
    unmount()

    renderApp('/identities/i1', [
      { path: PERSON, ...apiError('LIBRARY_UNAVAILABLE', 'The library is not available.', 503) },
    ])
    expect(
      await screen.findByRole('heading', { name: 'This person could not be loaded' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('The library is not available.')
  })

  it('shows the backend message when the appearances cannot be loaded', async () => {
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity() },
      {
        path: `${PERSON}/occurrences`,
        ...apiError('LIBRARY_UNAVAILABLE', 'The library is not available.', 503),
      },
    ])

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The appearances could not be loaded: The library is not available.',
    )
  })

  it('keeps the faces of a recycled image and says where they come from', async () => {
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ occurrence_count: 2, source_count: 2 }) },
      {
        path: `${PERSON}/occurrences`,
        respond: page([
          occurrence({ id: 'o1', source_id: 's1', source_display_name: 'beach.png' }),
          occurrence({
            id: 'o2',
            source_id: 's2',
            source_display_name: 'party.jpg',
            source_recycled: true,
          }),
        ]),
      },
      media,
    ])

    const party = await screen.findByRole('link', { name: /party\.jpg/ })
    const beach = screen.getByRole('link', { name: /beach\.png/ })

    expect(within(party).getByText('From an image in the recycle bin')).toBeInTheDocument()
    expect(within(beach).queryByText(/recycle bin/)).toBeNull()
    expect(screen.getByText(/Appears 2 times in 2 images, videos and cameras\./)).toBeInTheDocument() // still counted
  })
})
