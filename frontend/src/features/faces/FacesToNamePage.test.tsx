import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { failure, page, renderApp, type Handler } from '@/test/harness'
import { identity } from '@/test/fixtures'

const FACES = '/api/v1/faces-to-name'
const NAME = `${FACES}/name`
const BOB = {
  identity_id: 'i8',
  person: { id: 'p8', display_name: 'Bob', revision: 1 },
}

const face = (n: number, over: Record<string, unknown> = {}) => ({
  representation_id: `r${n}`,
  source_id: `s${n}`,
  bounding_box: { x: 0.2, y: 0.1, width: 0.3, height: 0.4 },
  similarity: null,
  ...over,
})
const group = (id: string, faces: unknown[], suggested: unknown = null) => ({
  id,
  suggested,
  faces,
})
const listing = (groups: { faces: unknown[] }[], over: Record<string, unknown> = {}) => {
  const faces = groups.reduce((n, g) => n + g.faces.length, 0)
  return {
    total_faces: faces,
    grouped_faces: faces,
    total_groups: groups.length,
    groups,
    ...over,
  }
}

function open(groups: { faces: unknown[] }[], extra: Handler[] = []) {
  return renderApp('/faces-to-name', [
    { path: FACES, respond: listing(groups) },
    { path: /\/sources\/s\d+\/media$/, respond: 'bytes' },
    { path: '/api/v1/identities', respond: page([identity({ id: 'i2' })]) },
    {
      method: 'POST',
      path: NAME,
      respond: { identity_id: 'i9', occurrence_ids: ['o1'] },
    },
    ...extra,
  ])
}

const alikeThree = group('g1', [face(1), face(2), face(3)])
const alikeTwo = group('g2', [face(4), face(5)])
const body = (calls: { path: string; body: unknown }[]) => calls.find((c) => c.path === NAME)?.body
const sorted = (value: unknown) => ({
  ...(value as Record<string, unknown>),
  representation_ids: [...(value as { representation_ids: string[] }).representation_ids].sort(),
})

describe('faces to name', () => {
  it('is in the main navigation', async () => {
    open([alikeThree])

    expect(await screen.findByRole('link', { name: 'Faces to name' })).toHaveAttribute(
      'href',
      '/faces-to-name',
    )
  })

  it('calls the groups a suggestion and a score a similarity score, never a probability', async () => {
    open([group('g1', [face(1, { similarity: 0.412 }), face(2, { similarity: 0.38 })], BOB)])

    await screen.findByRole('heading', { name: 'Faces to name' })

    expect(screen.getByText(/as a suggestion only: nothing is saved/)).toBeInTheDocument()
    expect(
      screen.getByText(/not the probability that they are the same person/),
    ).toBeInTheDocument()
    expect(await screen.findByText('Suggested: Bob')).toBeInTheDocument()
    expect(screen.getByText('similarity score 0.41')).toBeInTheDocument()
    expect(screen.queryByText(/%|certain|confidence/i)).toBeNull()
  })

  it('shows every face of a group selected to start with', async () => {
    open([alikeThree, group('g9', [face(9)])])

    const lookalikes = await screen.findByRole('group', {
      name: '3 faces that look alike',
    })

    for (const box of within(lookalikes).getAllByRole('checkbox', {
      name: /^Face \d$/,
    })) {
      expect(box).toBeChecked()
    }
    expect(screen.getByRole('group', { name: 'A face on its own' })).toBeInTheDocument()
  })

  it('says so when there is nothing to name, and when the faces could not be loaded', async () => {
    const empty = open([])
    expect(await screen.findByText('No faces to name')).toBeInTheDocument()
    empty.unmount()

    open(
      [],
      [
        {
          path: FACES,
          respond: () => failure(503, 'LIBRARY_UNAVAILABLE', 'The library is not available.'),
        },
      ],
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The faces to name could not be loaded: The library is not available.',
    )
  })

  it('takes a face out with one click: the rest stay selected and it stays on screen by itself', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree])
    const lookalikes = await screen.findByRole('group', {
      name: '3 faces that look alike',
    })

    await user.click(within(lookalikes).getAllByRole('button', { name: 'Not this person' })[1])

    const rest = screen.getByRole('group', { name: '2 faces that look alike' })
    for (const box of within(rest).getAllByRole('checkbox', {
      name: /^Face \d$/,
    })) {
      expect(box).toBeChecked()
    }
    const alone = screen.getByRole('group', { name: 'A face on its own' })
    expect(within(alone).getAllByRole('img')).toHaveLength(1)
    expect(within(alone).queryByRole('button', { name: 'Not this person' })).toBeNull()

    await user.click(within(rest).getByRole('button', { name: 'A new person…' }))
    await user.type(within(rest).getByLabelText('Name of the new person'), 'Cara')
    await user.click(within(rest).getByRole('button', { name: 'Name 2 faces' }))
    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r1', 'r3'],
      new_person_name: 'Cara',
    })
  })

  it('shows no score for a face taken out of a suggested group: it is not that person', async () => {
    const user = userEvent.setup()
    open([
      group(
        'g1',
        [1, 2, 3].map((n) => face(n, { similarity: 0.5 })),
        BOB,
      ),
    ])
    const lookalikes = await screen.findByRole('group', { name: '3 faces that look alike' })

    await user.click(within(lookalikes).getAllByRole('button', { name: 'Not this person' })[0])

    const alone = screen.getByRole('group', { name: 'A face on its own' })
    expect(within(alone).queryByText(/similarity score/)).toBeNull()
    expect(within(alone).queryByRole('button', { name: 'These are Bob' })).toBeNull()
    const rest = screen.getByRole('group', { name: '2 faces that look alike' })
    expect(within(rest).getAllByText('similarity score 0.50')).toHaveLength(2)
    expect(within(rest).getByRole('button', { name: 'These are Bob' })).toBeInTheDocument()
  })

  it('names only the faces that are ticked', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree])
    const lookalikes = await screen.findByRole('group', {
      name: '3 faces that look alike',
    })

    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 2' }))
    await user.click(within(lookalikes).getByRole('button', { name: 'A new person…' }))
    await user.type(within(lookalikes).getByLabelText('Name of the new person'), 'Cara')
    await user.click(within(lookalikes).getByRole('button', { name: 'Name 2 faces' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r1', 'r3'],
      new_person_name: 'Cara',
    })
  })

  it('names a group as the person suggested', async () => {
    const user = userEvent.setup()
    const { calls } = open([group('g1', [face(1), face(2)], BOB)])

    await user.click(await screen.findByRole('button', { name: 'These are Bob' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r1', 'r2'],
      identity_id: 'i8',
    })
  })

  it('names a group as anyone in the library', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeTwo])

    await user.click(
      await screen.findByRole('button', {
        name: 'Someone else in the library…',
      }),
    )
    expect(screen.getByRole('button', { name: 'Give 2 faces to this person' })).toBeDisabled()
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Choose a person' }), 'i2')
    await user.click(screen.getByRole('button', { name: 'Give 2 faces to this person' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r4', 'r5'],
      identity_id: 'i2',
    })
  })

  it('refreshes the groups once the faces are named', async () => {
    const user = userEvent.setup()
    let named = false
    const { calls } = open(
      [alikeTwo],
      [
        {
          path: FACES,
          respond: () => (named ? listing([]) : listing([alikeTwo])),
        },
        {
          method: 'POST',
          path: NAME,
          respond: () => {
            named = true
            return { identity_id: 'i9', occurrence_ids: ['o1', 'o2'] }
          },
        },
      ],
    )

    await user.click(await screen.findByRole('button', { name: 'A new person…' }))
    await user.type(screen.getByLabelText('Name of the new person'), 'Cara')
    await user.click(screen.getByRole('button', { name: 'Name 2 faces' }))

    expect(await screen.findByText('No faces to name')).toBeInTheDocument()
    expect(calls.filter((c) => c.path === FACES)).toHaveLength(2)
  })

  it('names groups picked together in one change', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree, alikeTwo])
    const first = await screen.findByRole('group', {
      name: '3 faces that look alike',
    })
    const second = screen.getByRole('group', {
      name: '2 faces that look alike',
    })

    await user.click(within(first).getAllByRole('button', { name: 'Not this person' })[0])
    await user.click(
      within(first).getByRole('checkbox', {
        name: 'Pick to name with other groups',
      }),
    )
    await user.click(
      within(second).getByRole('checkbox', {
        name: 'Pick to name with other groups',
      }),
    )

    const together = screen.getByRole('region', {
      name: 'Naming picked groups together',
    })
    expect(together).toHaveTextContent('2 groups picked: 4 faces will be named together')
    expect(within(first).queryByRole('button', { name: 'A new person…' })).toBeNull()
    await user.click(within(together).getByRole('button', { name: 'A new person…' }))
    await user.type(within(together).getByLabelText('Name of the new person'), 'Cara')
    await user.click(within(together).getByRole('button', { name: 'Name 4 faces' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r2', 'r3', 'r4', 'r5'],
      new_person_name: 'Cara',
    })
  })

  it('says nothing was saved when a face changed meanwhile, and offers to reload', async () => {
    const user = userEvent.setup()
    const message =
      'Nothing was saved: 1 of these faces changed since you opened this screen. Reload and look again.'
    const { calls } = open(
      [alikeTwo],
      [
        {
          method: 'POST',
          path: NAME,
          respond: () => failure(409, 'FACES_CHANGED', message),
        },
      ],
    )

    await user.click(await screen.findByRole('button', { name: 'A new person…' }))
    await user.type(screen.getByLabelText('Name of the new person'), 'Cara')
    await user.click(screen.getByRole('button', { name: 'Name 2 faces' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getAllByRole('checkbox', { name: /^Face \d$/ })).toHaveLength(2) // still shown
    await user.click(
      within(screen.getByRole('alert')).getByRole('button', {
        name: 'Reload the faces',
      }),
    )
    expect(calls.filter((c) => c.path === FACES).length).toBeGreaterThan(1)
  })

  it('shows the groups a page at a time', async () => {
    const user = userEvent.setup()
    const { calls } = open(
      [alikeThree],
      [
        {
          path: FACES,
          respond: (call) =>
            call.query.get('offset') === '0'
              ? listing([alikeThree], { total_groups: 21 })
              : listing([alikeTwo], { total_groups: 21 }),
        },
      ],
    )

    await screen.findByRole('group', { name: '3 faces that look alike' })
    expect(screen.getByText('Showing 1 of 21 groups')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show more groups' }))

    expect(
      await screen.findByRole('group', { name: '2 faces that look alike' }),
    ).toBeInTheDocument()
    expect(calls.filter((c) => c.path === FACES).map((c) => c.query.get('offset'))).toEqual([
      '0',
      '20',
    ])
  })

  it('does not offer to name more faces than can be named at once', async () => {
    const many = group(
      'g1',
      Array.from({ length: 501 }, (_, n) => face(n + 1)),
    )
    open([many])

    expect(await screen.findByText(/At most 500 faces can be named at a time/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'A new person…' })).toBeNull()
  })

  it('starts afresh when a reload puts other faces in a group', async () => {
    const user = userEvent.setup()
    let members = [face(1), face(2)]
    open([], [{ path: FACES, respond: () => listing([group('g1', members)]) }])
    await user.click(await screen.findByRole('button', { name: 'A new person…' }))
    await user.type(screen.getByLabelText('Name of the new person'), 'Cara')

    members = [face(1), face(3)] // the same group, one face swapped
    await user.click(screen.getByRole('button', { name: 'Reload the faces' }))

    await screen.findByRole('group', { name: '2 faces that look alike' })
    await vi.waitFor(() => expect(screen.queryByLabelText('Name of the new person')).toBeNull())
    expect(screen.getByRole('button', { name: 'A new person…' })).toBeInTheDocument()
  })

  it('shows a face once when pages overlap', async () => {
    const user = userEvent.setup()
    open(
      [],
      [
        {
          path: FACES,
          respond: (call) =>
            call.query.get('offset') === '0'
              ? listing([alikeTwo], { total_groups: 21 })
              : listing([group('g3', [face(4), face(6)])], { total_groups: 21 }),
        },
      ],
    )

    await screen.findByRole('group', { name: '2 faces that look alike' })
    await user.click(screen.getByRole('button', { name: 'Show more groups' }))

    expect(await screen.findByRole('group', { name: 'A face on its own' })).toBeInTheDocument()
    expect(screen.getAllByRole('checkbox', { name: /^Face \d$/ })).toHaveLength(3) // r4 once
  })

  it('does not name a face whose picture could not be shown unless it is ticked', async () => {
    open(
      [group('g1', [face(1), face(2)])],
      [{ path: '/api/v1/sources/s2/media', respond: () => failure(404, 'NOT_FOUND', 'Gone.') }],
    )

    const lookalikes = await screen.findByRole('group', { name: '2 faces that look alike' })

    expect(await within(lookalikes).findByText(/picture could not be loaded/)).toBeInTheDocument()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 1' })).toBeChecked()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).not.toBeChecked()
  })

  it('does not name a face whose picture cannot be drawn either', async () => {
    open([group('g1', [face(1), face(2)])])
    const lookalikes = await screen.findByRole('group', { name: '2 faces that look alike' })
    await vi.waitFor(() => expect(within(lookalikes).getAllByRole('img')).toHaveLength(2))
    const pictures = within(lookalikes).getAllByRole('img')

    fireEvent.error(pictures[1]) // the bytes came, but they are not a picture

    expect(await within(lookalikes).findByText(/picture could not be loaded/)).toBeInTheDocument()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).not.toBeChecked()
  })

  it('keeps the keyboard in the group when a face is taken out', async () => {
    const user = userEvent.setup()
    open([alikeThree])
    const lookalikes = await screen.findByRole('group', { name: '3 faces that look alike' })
    within(lookalikes).getAllByRole('button', { name: 'Not this person' })[0].focus()

    await user.keyboard('{Enter}')

    expect(document.activeElement).toBe(
      screen.getByRole('heading', { name: '2 faces that look alike' }),
    )
  })

  it('works by keyboard alone', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree])
    await screen.findByRole('group', { name: '3 faces that look alike' })

    const reach = async (find: () => HTMLElement) => {
      for (let step = 0; step < 40 && document.activeElement !== find(); step += 1) {
        await user.tab()
      }
      expect(document.activeElement).toBe(find())
    }
    const lookalikes = () => screen.getByRole('group', { name: /faces that look alike/ })

    await reach(
      () =>
        within(lookalikes()).getAllByRole('button', {
          name: 'Not this person',
        })[0],
    )
    await user.keyboard('{Enter}') // face 1 leaves the group
    const rest = () => screen.getByRole('group', { name: '2 faces that look alike' })
    await reach(() => within(rest()).getByRole('checkbox', { name: 'Face 2' }))
    await user.keyboard(' ') // untick the second face of what is left
    await reach(() => within(rest()).getByRole('button', { name: 'A new person…' }))
    await user.keyboard('{Enter}')
    await reach(() => within(rest()).getByLabelText('Name of the new person'))
    await user.keyboard('Cara{Enter}')

    expect(body(calls)).toEqual({
      representation_ids: ['r2'],
      new_person_name: 'Cara',
    })
  })
})
