import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useUi } from '@/state/ui'
import { identity, occurrence } from '@/test/fixtures'
import { type Call, Reply, failure, page, renderApp, source } from '@/test/harness'

const chooseExportFolder = vi.hoisted(() => vi.fn<() => Promise<string | null>>())
vi.mock('@/native/backend', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/native/backend')>()),
  chooseExportFolder,
}))

const PERSON = '/api/v1/identities/i1'
const exportOf = /\/api\/v1\/sources\/[^/]+\/export$/
const seen = (id: string, overrides = {}) =>
  occurrence({ id: `o-${id}`, source_id: id, source_display_name: `${id}.jpg`, ...overrides })

function person(occurrences: ReturnType<typeof occurrence>[][], respond: (call: Call) => object | Promise<object>) {
  return renderApp('/identities/i1', [
    { path: PERSON, respond: identity() },
    {
      path: `${PERSON}/occurrences`,
      respond: (call: Call) => {
        const at = Number(call.query.get('cursor') ?? 0)
        return page(occurrences[at] ?? [], at + 1 < occurrences.length ? String(at + 1) : null)
      },
    },
    { path: /\/(media|crop|preview)$/, respond: 'bytes' },
    { method: 'POST', path: exportOf, respond },
  ])
}
const exported = (calls: Call[]) => calls.filter((c) => exportOf.test(c.path))
const button = () => screen.findByRole('button', { name: 'Copy these photos to a folder' })

beforeEach(() => {
  useUi.setState({ working: 0 })
  chooseExportFolder.mockReset().mockResolvedValue('D:\\for mum')
})

describe('copying photos out', () => {
  it('copies each photo of a person once, from every page, and says what it left out', async () => {
    const { calls } = person(
      [
        [seen('s1'), seen('s1', { id: 'twice' }), seen('bin', { source_recycled: true })],
        [seen('s2'), seen('v1', { source_type: 'VIDEO' }), seen('s3')],
      ],
      (call) => {
        if (call.path.includes('/s3/')) return failure(409, 'EXPORT_FAILED', 'It could not be written.')
        return { file_name: 'a.jpg', already_there: call.path.includes('/s2/') }
      },
    )
    await userEvent.click(await button())

    expect(
      await screen.findByText(
        'Copied 1 file to D:\\for mum. 1 was there already. 1 could not be copied: s3.jpg (It could not be written.) 1 video was left out: copy a video from its own page.',
      ),
    ).toHaveAttribute('role', 'status')
    expect(exported(calls).map((c) => [c.path.split('/').at(-2), c.body])).toEqual(
      ['s1', 's2', 's3'].map((id) => [id, { folder: 'D:\\for mum' }]),
    )
    expect(useUi.getState().working).toBe(0)
  })

  it('stops after the photo in hand', async () => {
    let finish: (reply: object) => void = () => {}
    const { calls } = person([[seen('s1'), seen('s2')]], () => new Promise<object>((done) => (finish = done)))
    await userEvent.click(await button())
    const main = await screen.findByRole('button', { name: 'Copying 1 of 2…' })
    expect(main).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByText(/Stay on this page until it is done/)).toHaveAttribute('role', 'status')

    await waitFor(() => expect(exported(calls)).toHaveLength(1))
    await userEvent.click(main) // (does nothing: it is busy)
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(main).toHaveTextContent('Stopping…')
    finish({ file_name: 's1.jpg', already_there: false })

    expect(
      await screen.findByText('Copied 1 file to D:\\for mum. Stopped: 1 not copied.'),
    ).toBeInTheDocument()
    expect(exported(calls)).toHaveLength(1)
    expect(chooseExportFolder).toHaveBeenCalledTimes(1)
    expect(main).toHaveFocus() // (Stop had it, and is gone)
  })

  it('can be stopped while it is still looking for the photos', async () => {
    let more: (reply: object) => void = () => {}
    let asked = 0
    const { calls } = renderApp('/identities/i1', [
      { path: PERSON, respond: identity() },
      {
        path: `${PERSON}/occurrences`,
        respond: () => {
          asked += 1
          if (asked === 1) return page([seen('s1')], '1') // (the page's own list)
          return new Promise<object>((done) => (more = done))
        },
      },
      { path: /\/(media|crop|preview)$/, respond: 'bytes' },
      { method: 'POST', path: exportOf, respond: {} },
    ])
    await userEvent.click(await button())
    await waitFor(() => expect(asked).toBe(2))
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    more(page([seen('s1')], '1'))

    expect(await screen.findByText('Stopped: nothing was copied.')).toBeInTheDocument()
    expect(asked).toBe(2)
    expect(exported(calls)).toEqual([])
  })

  it('ends after the photo in hand when the page is left', async () => {
    let finish: (reply: object) => void = () => {}
    const { calls, unmount } = person(
      [[seen('s1'), seen('s2')]],
      () => new Promise<object>((done) => (finish = done)),
    )
    await userEvent.click(await button())
    await waitFor(() => expect(exported(calls)).toHaveLength(1))
    unmount()
    finish({ file_name: 's1.jpg', already_there: false })

    await waitFor(() => expect(useUi.getState().working).toBe(0))
    expect(exported(calls)).toHaveLength(1)
  })

  it('names some of many photos that fail', async () => {
    person([['a', 'b', 'c', 'd', 'e', 'f', 'g'].map((id) => seen(id))], () =>
      failure(409, 'EXPORT_FAILED', 'No room.'),
    )
    await userEvent.click(await button())

    expect(await screen.findByText(/7 could not be copied: a.jpg, .*e.jpg and 2 more \(No room.\)/)).toBeInTheDocument()
  })

  it('does nothing when no folder is picked', async () => {
    chooseExportFolder.mockResolvedValue(null)
    const { calls } = person([[seen('s1')]], () => ({}))
    await userEvent.click(await button())

    await waitFor(async () => expect(await button()).toBeEnabled())
    expect(exported(calls)).toEqual([])
  })

  it('copies one photo or video from its own page', async () => {
    renderApp('/library/source/s1', [
      { path: '/api/v1/sources/s1', respond: source({ type: 'VIDEO', display_name: 'trip' }) },
      { path: /\/sources\/s1\/(occurrences|processing-runs|unresolved.*|faces.*)$/, respond: page([]) },
      {
        method: 'POST',
        path: exportOf,
        respond: new Reply(200, { file_name: 'trip.mp4', already_there: false }),
      },
    ])
    await userEvent.click(await screen.findByRole('button', { name: 'Copy to a folder' }))

    expect(await screen.findByText('Copied 1 file to D:\\for mum.')).toBeInTheDocument()
  })
})
