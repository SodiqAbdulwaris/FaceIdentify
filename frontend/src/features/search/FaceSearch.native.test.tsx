import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from '@/test/harness'

const choosePicture = vi.hoisted(() => vi.fn<() => Promise<string | null>>())
vi.mock('@/native/backend', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/native/backend')>()),
  inShell: () => true,
  choosePicture,
}))

const FACE = '/api/v1/search/face'
const answer = { faces: [], ranking: { plan: 'FACE_QUERY', policy_version: 'v', similarity: 'x' } }

beforeEach(() => {
  choosePicture.mockReset() // (not returned: a returned function would run as cleanup)
})

describe('face search in the desktop app', () => {
  it('searches with the path of the picture chosen in the native dialog, sending no bytes', async () => {
    choosePicture.mockResolvedValue('C:/pictures/a.png')
    const { calls } = renderApp('/search', [{ method: 'POST', path: FACE, respond: answer }])

    await userEvent.setup().click(screen.getByRole('button', { name: 'Choose a picture' }))

    await waitFor(() => expect(calls.filter((c) => c.path === FACE)).toHaveLength(1))
    expect(calls.find((c) => c.path === FACE)?.body).toEqual({ path: 'C:/pictures/a.png' })
    await screen.findByText('No face was found in this picture.')
  })

  it('shows the crop for the searched path and clears it', async () => {
    choosePicture.mockResolvedValue('C:/pictures/a.png')
    const { calls } = renderApp('/search', [{ method: 'POST', path: FACE, respond: {
      ...answer, faces: [{ index: 3, bounding_box: { x: 0, y: 0, width: 1, height: 1 }, detection_score: 0.9, status: 'UNKNOWN', reason: 'x', identity_answer: null, possible_people: [], retrieval_complete: true }],
      crops: [{ index: 3, status: 'available', data_base64: 'YWJj', mime_type: 'image/jpeg', placement: { x: .2, y: 0, width: .8, height: 1 } }],
    } }])
    await userEvent.setup().click(screen.getByRole('button', { name: 'Choose a picture' }))
    const image = await screen.findByRole('img', { name: 'Face 4' })
    expect(image).toHaveStyle({ left: '20%', width: '80%' })
    const cropUrl = image.getAttribute('src')
    expect(calls.find((call) => call.path === FACE)?.query.get('include_crops')).toBe('true')
    await userEvent.click(screen.getByRole('button', { name: 'Clear results' }))
    await waitFor(() => expect(screen.queryByRole('img', { name: 'Face 4' })).toBeNull())
    expect(URL.revokeObjectURL).toHaveBeenCalledWith(cropUrl)
  })

  it('does not show a late result after choosing another picture', async () => {
    choosePicture.mockResolvedValueOnce('C:/pictures/first.png').mockResolvedValueOnce('C:/pictures/second.png')
    let finish!: () => void
    renderApp('/search', [{ method: 'POST', path: FACE, respond: (call) => {
      if ((call.body as { path: string }).path.endsWith('first.png')) return new Promise((resolve) => { finish = () => resolve({ ...answer, faces: [{ index: 0 }] }) })
      return { ...answer, faces: [{ index: 1, bounding_box: { x: 0, y: 0, width: 1, height: 1 }, detection_score: .9, status: 'UNKNOWN', reason: 'x', identity_answer: null, possible_people: [], retrieval_complete: true }], crops: [{ index: 1, status: 'unavailable' }] }
    } }])
    await userEvent.click(screen.getByRole('button', { name: 'Choose a picture' }))
    await waitFor(() => expect(finish).toBeDefined())
    await userEvent.click(screen.getByRole('button', { name: 'Choose a picture' }))
    expect(await screen.findByRole('region', { name: 'Face 2 of the picture' })).toBeInTheDocument()
    finish()
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Face 1 of the picture' })).toBeNull())
  })

  it('says so when the dialog cannot be opened', async () => {
    choosePicture.mockImplementation(async () => {
      throw new Error('the dialog task failed')
    })
    renderApp('/search', [])

    await userEvent.setup().click(screen.getByRole('button', { name: 'Choose a picture' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The file dialog could not be opened')
  })

  it('does nothing when the dialog is cancelled', async () => {
    choosePicture.mockResolvedValue(null)
    const { calls } = renderApp('/search', [])

    await userEvent.setup().click(screen.getByRole('button', { name: 'Choose a picture' }))

    await waitFor(() => expect(choosePicture).toHaveBeenCalledTimes(1))
    expect(calls.filter((c) => c.path === FACE)).toHaveLength(0)
  })
})
