import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { failure, page, renderApp, type Handler } from '@/test/harness'
import { crop, identity } from '@/test/fixtures'
import { useUi } from '@/state/ui'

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
  face_crop: crop(`s${n}`, `ob${n}`),
  similarity: null,
  ...over,
})
// (a suggested group's faces clearly resemble the person, unless a test says otherwise)
const group = (id: string, faces: unknown[], suggested: unknown = null) => ({
  id,
  suggested,
  faces: faces.map((f) => ({ clear: suggested !== null, ...(f as object) })),
})
const listing = (groups: { faces: unknown[] }[], over: Record<string, unknown> = {}) => {
  const faces = groups.reduce((n, g) => n + g.faces.length, 0)
  return {
    total_faces: faces,
    grouped_faces: faces,
    unclear_faces: 0,
    ignored_faces: 0,
    total_groups: groups.length,
    groups,
    ...over,
  }
}

const searched = (people: unknown[] = [], identities: unknown[] = []) => ({
  results: { people, identities, sources: [], occurrences: [] },
})

function open(groups: { faces: unknown[] }[], extra: Handler[] = []) {
  return renderApp('/faces-to-name', [
    { path: FACES, respond: listing(groups) },
    { path: '/api/v1/identities', respond: page([identity({ id: 'i2' })]) },
    { path: /\/identities\/i\d$/, respond: identity({ id: 'i8', person: BOB.person }) },
    { path: '/api/v1/search', respond: searched() },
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

// jsdom draws no pictures: a face counts as drawn once its <img> has a source and "loads".
let drawPictures = true
let held: (() => void)[] | null = null // loads a test keeps back until it lets them go
beforeEach(() => {
  drawPictures = true
  held = null
  useUi.setState({ allGroups: true }) // (one question at a time has its own tests, at the end)
  const setAttribute = Element.prototype.setAttribute
  vi.spyOn(Element.prototype, 'setAttribute').mockImplementation(function (
    this: Element,
    name: string,
    value: string,
  ) {
    setAttribute.call(this, name, value)
    if (drawPictures && this instanceof HTMLImageElement && name === 'src') {
      const load = () => this.dispatchEvent(new Event('load'))
      if (held) held.push(load)
      else queueMicrotask(load)
    }
  })
  vi.spyOn(HTMLImageElement.prototype, 'naturalWidth', 'get').mockReturnValue(100)
  vi.spyOn(HTMLImageElement.prototype, 'naturalHeight', 'get').mockReturnValue(100)
})

/** A group once every picture in it has been drawn (a face is named only then). */
async function groupOnScreen(options: { name: string }) {
  const found = await screen.findByRole('group', options)
  await vi.waitFor(() => expect(within(found).queryAllByText('Loading…')).toHaveLength(0))
  return found
}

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

    const lookalikes = await groupOnScreen({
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
    const lookalikes = await groupOnScreen({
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

    await user.type(within(rest).getByLabelText('Who is this?'), 'Cara')
    await user.click(within(rest).getByRole('button', { name: 'New person called “Cara”' }))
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
    const lookalikes = await groupOnScreen({ name: '3 faces that look alike' })

    await user.click(within(lookalikes).getAllByRole('button', { name: 'Not this person' })[0])

    const alone = screen.getByRole('group', { name: 'A face on its own' })
    expect(within(alone).queryByText(/similarity score/)).toBeNull()
    expect(within(alone).queryByRole('button', { name: 'These are Bob' })).toBeNull()
    const rest = screen.getByRole('group', { name: '2 faces that look alike' })
    expect(within(rest).getAllByText('similarity score 0.50')).toHaveLength(2)
    expect(within(rest).getByRole('button', { name: 'These are Bob' })).toBeInTheDocument()
  })

  it('names video faces by their own pictures, without loading the video', async () => {
    const user = userEvent.setup()
    const crop = (n: number) => `/api/v1/sources/v1/faces/ob${n}/crop`
    const seen = (n: number) =>
      face(n, {
        source_id: 'v1',
        face_crop: { id: `ob${n}`, kind: 'FACE_CROP', url: crop(n), content_type: 'image/jpeg' },
      })
    const { calls } = open(
      [group('g1', [seen(1), seen(2)])],
      [
        { path: crop(1), respond: 'bytes' },
        { path: crop(2), respond: failure(404, 'MEDIA_NOT_FOUND', 'Gone.') },
      ],
    )

    expect(await screen.findByText(/picture could not be loaded/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Face 2' })).not.toBeChecked()
    await user.type(await screen.findByLabelText('Who is this?'), 'Cara')
    await user.click(screen.getByRole('button', { name: 'New person called “Cara”' }))

    expect(body(calls)).toEqual({ representation_ids: ['r1'], new_person_name: 'Cara' })
    expect(calls.some((c) => c.path.endsWith('/media'))).toBe(false)
  })

  it('names only the faces that are ticked', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree])
    const lookalikes = await groupOnScreen({
      name: '3 faces that look alike',
    })

    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 2' }))
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')
    await user.click(within(lookalikes).getByRole('button', { name: 'New person called “Cara”' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r1', 'r3'],
      new_person_name: 'Cara',
    })
  })

  it('names a group as the person suggested', async () => {
    const user = userEvent.setup()
    const { calls } = open([group('g1', [face(1), face(2)], BOB)])
    await groupOnScreen({ name: '2 faces that look alike' })

    await user.click(await screen.findByRole('button', { name: 'These are Bob' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r1', 'r2'],
      identity_id: 'i8',
    })
  })

  it('offers everyone in the library before a name is typed', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeTwo])
    await groupOnScreen({ name: '2 faces that look alike' })

    await user.click(screen.getByLabelText('Who is this?'))
    const people = await screen.findByRole('list', { name: 'Give 2 faces to' })
    await user.click(within(people).getByRole('button'))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r4', 'r5'],
      identity_id: 'i2',
    })
  })

  describe('a new person with a name someone already has', () => {
    const ask = async (found: unknown[]) => {
      const user = userEvent.setup()
      const { calls } = open(
        [alikeTwo],
        [
          { path: '/api/v1/identities/i8', respond: identity({ id: 'i8', person: BOB.person }) },
          { path: '/api/v1/identities/i7', respond: identity({ id: 'i7', person: BOB.person }) },
          {
            method: 'POST',
            path: NAME,
            respond: ({ body: sent }) => {
              const { new_person_name: name, allow_same_name: allowed } = sent as {
                new_person_name?: string
                allow_same_name?: boolean
              }
              return name && !allowed
                ? failure(409, 'PERSON_NAME_IN_USE', 'Already used.', { people: found })
                : { identity_id: 'i8', occurrence_ids: ['o1', 'o2'] }
            },
          },
        ],
      )
      await user.type(await screen.findByLabelText('Who is this?'), 'Bob')
      await user.click(screen.getByRole('button', { name: 'New person called “Bob”' }))
      const question = await screen.findByRole('group', { name: 'This name is already used' })
      const press = async (name: string) => {
        const button = within(question).getByRole('button', { name })
        await vi.waitFor(() => expect(button).toBeEnabled())
        await user.click(button)
        expect(await screen.findByText('Named 2 faces as Bob.')).toBeInTheDocument()
        return sorted(calls.filter((c) => c.path === NAME).at(-1)?.body)
      }
      return { question, press }
    }

    it('gives the faces to that person on "yes"', async () => {
      const { question, press } = await ask([{ person_id: 'p8', identity_id: 'i8' }])
      expect(question).toHaveTextContent('You already have someone called Bob.')
      expect(await press('Yes, this is Bob')).toEqual({
        representation_ids: ['r4', 'r5'],
        identity_id: 'i8',
      })
    })

    it('lets the user pick which one, when two people are already called that', async () => {
      const { question, press } = await ask([
        { person_id: 'p8', identity_id: 'i8' },
        { person_id: 'p7', identity_id: 'i7' },
      ])
      expect(question).toHaveTextContent('You already have 2 people called Bob.')
      expect(await press('Yes, this is Bob (2 of 2)')).toEqual({
        representation_ids: ['r4', 'r5'],
        identity_id: 'i7',
      })
    })

    it('drops the question once other faces are ticked, and asks again for those', async () => {
      const asked = { name: 'This name is already used' }
      await ask([{ person_id: 'p8', identity_id: 'i8' }])

      await userEvent.click(screen.getByRole('checkbox', { name: 'Face 2' }))

      expect(screen.queryByRole('group', asked)).toBeNull()
      expect(screen.queryByRole('alert')).toBeNull()
      await userEvent.click(screen.getByLabelText('Who is this?'))
      await userEvent.click(screen.getByRole('button', { name: 'New person called “Bob”' }))
      expect(await screen.findByRole('group', asked)).toBeInTheDocument()
    })

    it('gives them to someone known by name only', async () => {
      const { press } = await ask([{ person_id: 'p8', identity_id: null }])
      expect(await press('Yes, this is Bob')).toEqual({
        representation_ids: ['r4', 'r5'],
        person_id: 'p8',
      })
    })

    it('makes a second person with the name on "a different person"', async () => {
      const { press } = await ask([{ person_id: 'p8', identity_id: 'i8' }])
      expect(await press('No, a different person')).toEqual({
        representation_ids: ['r4', 'r5'],
        new_person_name: 'Bob',
        allow_same_name: true,
      })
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

    await user.type(await screen.findByLabelText('Who is this?'), 'Cara')
    await user.click(screen.getByRole('button', { name: 'New person called “Cara”' }))

    expect(await screen.findByText('No faces to name')).toBeInTheDocument()
    expect(calls.filter((c) => c.path === FACES)).toHaveLength(2)
  })

  it('names groups picked together in one change', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree, alikeTwo])
    const first = await groupOnScreen({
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
    expect(within(first).queryByLabelText('Who is this?')).toBeNull()
    await user.type(within(together).getByLabelText('Who is this?'), 'Cara')
    await user.click(within(together).getByRole('button', { name: 'New person called “Cara”' }))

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

    await user.type(await screen.findByLabelText('Who is this?'), 'Cara')
    await user.click(screen.getByRole('button', { name: 'New person called “Cara”' }))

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

    await groupOnScreen({ name: '3 faces that look alike' })
    expect(screen.getByText('Showing 1 of 21 groups')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show more groups' }))

    expect(await groupOnScreen({ name: '2 faces that look alike' })).toBeInTheDocument()
    expect(calls.filter((c) => c.path === FACES).map((c) => c.query.get('offset'))).toEqual([
      '0',
      '20',
    ])
  })

  it('does not offer to name more faces than can be named at once', async () => {
    const many = group(
      'g1',
      Array.from({ length: 501 }, (_, n) => face(n + 1, { source_id: 's1' })),
    )
    open([many])
    await groupOnScreen({ name: '501 faces that look alike' })

    expect(await screen.findByText(/At most 500 faces can be named at a time/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Who is this?')).toBeNull()
  })

  it('starts afresh when a reload puts other faces in a group', async () => {
    const user = userEvent.setup()
    let members = [face(1), face(2)]
    open([], [{ path: FACES, respond: () => listing([group('g1', members)]) }])
    await user.type(await screen.findByLabelText('Who is this?'), 'Cara')

    members = [face(1), face(3)] // the same group, one face swapped
    await user.click(screen.getByRole('button', { name: 'Reload the faces' }))

    await groupOnScreen({ name: '2 faces that look alike' })
    await vi.waitFor(() => expect(screen.getByLabelText('Who is this?')).toHaveValue(''))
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

    await groupOnScreen({ name: '2 faces that look alike' })
    await user.click(screen.getByRole('button', { name: 'Show more groups' }))

    expect(await groupOnScreen({ name: 'A face on its own' })).toBeInTheDocument()
    expect(screen.getAllByRole('checkbox', { name: /^Face \d$/ })).toHaveLength(3) // r4 once
  })

  it('does not name a face whose picture could not be shown unless it is ticked on purpose', async () => {
    const user = userEvent.setup()
    const { calls } = open(
      [group('g1', [face(1), face(2)])],
      [{ path: crop('s2', 'ob2').url, respond: () => failure(404, 'NOT_FOUND', 'Gone.') }],
    )

    const lookalikes = await groupOnScreen({ name: '2 faces that look alike' })

    expect(await within(lookalikes).findByText(/picture could not be loaded/)).toBeInTheDocument()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 1' })).toBeChecked()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).not.toBeChecked()
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')
    expect(within(lookalikes).getByRole('button', { name: 'Ignore 1 face' })).toBeInTheDocument()

    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })) // on purpose
    await user.click(within(lookalikes).getByLabelText('Who is this?'))
    await user.click(within(lookalikes).getByRole('button', { name: 'New person called “Cara”' }))

    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r1', 'r2'],
      new_person_name: 'Cara',
    })
  })

  it('does not name a face whose picture cannot be drawn either', async () => {
    drawPictures = false // the bytes come, but they are not a picture: no face is ever drawn
    open([group('g1', [face(1), face(2)])])
    const lookalikes = await screen.findByRole('group', { name: '2 faces that look alike' })
    await vi.waitFor(() => expect(within(lookalikes).getAllByRole('img')).toHaveLength(2))
    const pictures = within(lookalikes).getAllByRole('img')

    fireEvent.error(pictures[1]) // the bytes came, but they are not a picture

    expect(await within(lookalikes).findByText(/picture could not be loaded/)).toBeInTheDocument()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).not.toBeChecked()
  })

  it('names only the faces whose pictures have been drawn, and counts the same', async () => {
    const user = userEvent.setup()
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => (release = resolve))
    const { calls } = open(
      [group('g1', [face(1), face(2)])],
      [
        {
          path: crop('s2', 'ob2').url,
          respond: async () => {
            await held // the second picture is still on its way
            return 'bytes'
          },
        },
      ],
    )
    const lookalikes = await screen.findByRole('group', { name: '2 faces that look alike' })
    await vi.waitFor(() =>
      expect(within(lookalikes).getByRole('checkbox', { name: 'Face 1' })).toBeChecked(),
    )
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')

    expect(within(lookalikes).queryByRole('alert')).toBeNull() // loading is not a failure
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).toBeDisabled()
    await user.click(within(lookalikes).getByRole('button', { name: 'New person called “Cara”' }))
    expect(body(calls)).toEqual({ representation_ids: ['r1'], new_person_name: 'Cara' })

    release()
    await vi.waitFor(() =>
      expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).toBeChecked(),
    )
    expect(within(lookalikes).getByRole('button', { name: 'Ignore 2 faces' })).toBeInTheDocument()
  })

  it('does not name faces in a picked group that never came near the screen', async () => {
    class Never {
      observe() {}
      disconnect() {}
      unobserve() {}
    }
    vi.stubGlobal('IntersectionObserver', Never)
    const user = userEvent.setup()
    open([alikeThree])
    const lookalikes = await screen.findByRole('group', { name: '3 faces that look alike' })

    await user.click(
      within(lookalikes).getByRole('checkbox', { name: 'Pick to name with other groups' }),
    )

    const together = screen.getByRole('region', { name: 'Naming picked groups together' })
    expect(together).toHaveTextContent('1 group picked: 0 faces will be named together')
    expect(within(together).queryByLabelText('Who is this?')).toBeNull()
  })

  it('drops a typed name when a face that was hidden by an overlap appears in the card', async () => {
    const user = userEvent.setup()
    let overlap = true
    open(
      [],
      [
        {
          path: FACES,
          respond: (call) => {
            const first = call.query.get('offset') === '0'
            // the second group is the same both times; the first no longer holds r3
            const a = group('gA', overlap ? [face(1), face(2), face(3)] : [face(1), face(2)])
            const b = group('gB', [face(3), face(4)])
            return first ? listing([a], { total_groups: 21 }) : listing([b], { total_groups: 21 })
          },
        },
      ],
    )
    await groupOnScreen({ name: '3 faces that look alike' })
    await user.click(screen.getByRole('button', { name: 'Show more groups' }))
    // r3 is shown with the first group; the second card shows only r4 for now
    const second = await groupOnScreen({ name: 'A face on its own' })
    await user.type(within(second).getByLabelText('Who is this?'), 'Cara')

    overlap = false // the overlap goes away: r3 appears in the second card on the next reading
    await user.click(screen.getByRole('button', { name: 'Reload the faces' }))

    await vi.waitFor(() =>
      expect(screen.getAllByRole('group', { name: '2 faces that look alike' })).toHaveLength(2),
    )
    const grown = screen.getAllByRole('group', { name: '2 faces that look alike' })[1]
    expect(within(grown).getAllByRole('checkbox', { name: /^Face \d$/ })).toHaveLength(2)
    expect(within(grown).getByLabelText('Who is this?')).toHaveValue('') // a new card
  })

  it('keeps a typed name when a face is taken out of the card', async () => {
    const user = userEvent.setup()
    open([alikeThree])
    const lookalikes = await groupOnScreen({ name: '3 faces that look alike' })
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')

    await user.click(within(lookalikes).getAllByRole('button', { name: 'Not this person' })[0])

    const rest = screen.getByRole('group', { name: '2 faces that look alike' })
    expect(within(rest).getByLabelText('Who is this?')).toHaveValue('Cara')
  })

  it('stops offering the suggested person when the faces left do not carry it', async () => {
    const user = userEvent.setup()
    open([
      group(
        'g1',
        [
          face(1, { similarity: 0.7 }),
          face(2),
          face(3, { clear: false }),
          face(4, { clear: false }),
        ],
        BOB,
      ),
    ])
    const lookalikes = await groupOnScreen({ name: '4 faces that look alike' })
    expect(within(lookalikes).getByRole('button', { name: 'These are Bob' })).toBeInTheDocument()

    await user.click(within(lookalikes).getAllByRole('button', { name: 'Not this person' })[0])

    const rest = screen.getByRole('group', { name: '3 faces that look alike' })
    expect(within(rest).queryByRole('button', { name: 'These are Bob' })).toBeNull()
    expect(within(rest).queryByText('Suggested: Bob')).toBeNull()
    expect(within(rest).getByLabelText('Who is this?')).toBeInTheDocument()
  })

  it('stops offering the suggested person when the faces that carry it are unticked', async () => {
    const user = userEvent.setup()
    open([group('g1', [face(1, { clear: true }), face(2, { clear: false })], BOB)])
    const lookalikes = await groupOnScreen({ name: '2 faces that look alike' })

    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 1' }))

    expect(within(lookalikes).queryByRole('button', { name: 'These are Bob' })).toBeNull()
    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 1' }))
    expect(within(lookalikes).getByRole('button', { name: 'These are Bob' })).toBeInTheDocument()
  })

  it('says how many faces were named and moves focus there, though the card is gone', async () => {
    const user = userEvent.setup()
    let named = false
    open(
      [],
      [
        { path: FACES, respond: () => (named ? listing([]) : listing([alikeTwo])) },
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
    await groupOnScreen({ name: '2 faces that look alike' })

    await user.type(await screen.findByLabelText('Who is this?'), 'Cara')
    await user.click(screen.getByRole('button', { name: 'New person called “Cara”' }))

    const notice = await screen.findByRole('status', { name: 'Naming result' })
    expect(notice).toHaveTextContent('Named 2 faces as Cara.')
    await vi.waitFor(() => expect(screen.queryByRole('group')).toBeNull()) // the card went
    expect(document.activeElement).toBe(notice)
  })

  it('says how many faces were sent, whatever changes while the save is under way', async () => {
    const user = userEvent.setup()
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => (release = resolve))
    const { calls } = open(
      [alikeTwo],
      [
        {
          method: 'POST',
          path: NAME,
          respond: async () => {
            await held
            return { identity_id: 'i9', occurrence_ids: ['o1', 'o2'] }
          },
        },
      ],
    )
    const lookalikes = await groupOnScreen({ name: '2 faces that look alike' })
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')
    await user.click(within(lookalikes).getByRole('button', { name: 'New person called “Cara”' }))

    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })) // meanwhile
    release()

    expect(await screen.findByRole('status', { name: 'Naming result' })).toHaveTextContent(
      'Named 2 faces as Cara.',
    )
    expect(sorted(body(calls))).toEqual({
      representation_ids: ['r4', 'r5'],
      new_person_name: 'Cara',
    })
  })

  it('does not count a face whose picture has arrived but is not drawn yet', async () => {
    held = [] // the pictures arrive, but their load events are kept back
    open([alikeTwo])
    const lookalikes = await screen.findByRole('group', { name: '2 faces that look alike' })
    await vi.waitFor(() => expect(within(lookalikes).getAllByRole('img')).toHaveLength(2))

    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 1' })).toBeDisabled()
    expect(within(lookalikes).getByText('Tick at least one face to name it.')).toBeInTheDocument()

    held.splice(0).forEach((load) => load()) // now they are drawn
    await vi.waitFor(() =>
      expect(within(lookalikes).getByRole('checkbox', { name: 'Face 1' })).toBeChecked(),
    )
    expect(within(lookalikes).getByLabelText('Who is this?')).toBeInTheDocument()
  })

  it('does not name a face whose picture loaded and then failed', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeTwo])
    const lookalikes = await groupOnScreen({ name: '2 faces that look alike' })

    fireEvent.error(within(lookalikes).getAllByRole('img')[1])

    expect(await within(lookalikes).findByText(/picture could not be loaded/)).toBeInTheDocument()
    expect(within(lookalikes).getByRole('checkbox', { name: 'Face 2' })).not.toBeChecked()
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')
    await user.click(within(lookalikes).getByRole('button', { name: 'New person called “Cara”' }))
    expect(body(calls)).toEqual({ representation_ids: ['r4'], new_person_name: 'Cara' })
  })

  it('copes with the same group id on two pages that disagree about its faces', async () => {
    const user = userEvent.setup()
    open(
      [],
      [
        {
          path: FACES,
          respond: (call) =>
            call.query.get('offset') === '0'
              ? listing([group('a', [face(1), face(2)])], { total_groups: 21 })
              : listing([group('a', [face(1), face(3)])], { total_groups: 21 }),
        },
      ],
    )
    await groupOnScreen({ name: '2 faces that look alike' })

    await user.click(screen.getByRole('button', { name: 'Show more groups' }))

    expect(await screen.findByRole('group', { name: 'A face on its own' })).toBeInTheDocument()
    expect(screen.getAllByRole('checkbox', { name: /^Face \d$/ })).toHaveLength(3) // r1 once
  })

  it('does not bring back a pick that a reload discarded', async () => {
    const user = userEvent.setup()
    let faces = [face(1), face(2)]
    open([], [{ path: FACES, respond: () => listing([group('g1', faces)]) }])
    const card = () => screen.getByRole('group', { name: /faces that look alike/ })
    await groupOnScreen({ name: '2 faces that look alike' })
    await user.click(
      within(card()).getByRole('checkbox', { name: 'Pick to name with other groups' }),
    )
    expect(
      screen.getByRole('region', { name: 'Naming picked groups together' }),
    ).toBeInTheDocument()

    faces = [face(1), face(2), face(3)] // the group grows: a new card, not picked
    await user.click(screen.getByRole('button', { name: 'Reload the faces' }))
    await groupOnScreen({ name: '3 faces that look alike' })
    expect(screen.queryByRole('region', { name: 'Naming picked groups together' })).toBeNull()

    faces = [face(1), face(2)] // and back to what it was: still not picked
    await user.click(screen.getByRole('button', { name: 'Reload the faces' }))
    await groupOnScreen({ name: '2 faces that look alike' })
    expect(screen.queryByRole('region', { name: 'Naming picked groups together' })).toBeNull()
    expect(
      within(card()).getByRole('checkbox', { name: 'Pick to name with other groups' }),
    ).not.toBeChecked()
  })

  it('keeps a typed name when the face that was taken out is named elsewhere and the card is unchanged', async () => {
    const user = userEvent.setup()
    let faces = [face(1), face(2), face(3)]
    open([], [{ path: FACES, respond: () => listing([group('g1', faces)]) }])
    const lookalikes = await groupOnScreen({ name: '3 faces that look alike' })
    await user.type(within(lookalikes).getByLabelText('Who is this?'), 'Cara')
    await user.click(within(lookalikes).getAllByRole('button', { name: 'Not this person' })[2])
    await groupOnScreen({ name: '2 faces that look alike' })

    faces = [face(1), face(2)] // the third was named on its own meanwhile
    await user.click(screen.getByRole('button', { name: 'Reload the faces' }))

    await vi.waitFor(() =>
      expect(screen.queryByRole('group', { name: 'A face on its own' })).toBeNull(),
    )
    expect(screen.getByLabelText('Who is this?')).toHaveValue('Cara')
  })

  it('offers no suggestion once no face is being named', async () => {
    const user = userEvent.setup()
    open([group('g1', [face(1, { clear: true }), face(2, { clear: false })], BOB)])
    const lookalikes = await groupOnScreen({ name: '2 faces that look alike' })

    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 1' }))
    await user.click(within(lookalikes).getByRole('checkbox', { name: 'Face 2' }))

    expect(within(lookalikes).queryByText('Suggested: Bob')).toBeNull()
    expect(within(lookalikes).queryByRole('button', { name: 'These are Bob' })).toBeNull()
  })

  it('works by keyboard alone', async () => {
    const user = userEvent.setup()
    const { calls } = open([alikeThree])
    await groupOnScreen({ name: '3 faces that look alike' })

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
    await reach(() => within(rest()).getByLabelText('Who is this?'))
    await user.keyboard('Cara{Enter}') // Enter goes to the first choice and saves nothing yet
    expect(body(calls)).toBeUndefined()
    await user.keyboard('{Enter}')

    expect(body(calls)).toEqual({
      representation_ids: ['r2'],
      new_person_name: 'Cara',
    })
  })

  describe('who is this?', () => {
    const hit = (over: object) => ({ id: 'p8', display_name: 'Bob', identity_ids: ['i8'], ...over })

    it('offers the people whose name matches, before a new person', async () => {
      const user = userEvent.setup()
      const { calls } = open(
        [alikeTwo],
        [
          {
            path: '/api/v1/search',
            respond: searched(
              [hit({}), hit({ id: 'p7', display_name: 'Bobby', identity_ids: [] })],
              [{ id: 'i5', label: 'Person B0B123' }],
            ),
          },
        ],
      )
      await groupOnScreen({ name: '2 faces that look alike' })

      await user.type(screen.getByLabelText('Who is this?'), 'bob')

      const people = await screen.findByRole('list', { name: 'Give 2 faces to' })
      await within(people).findByRole('button', { name: 'Bobby' })
      expect(
        within(people)
          .getAllByRole('button')
          .map((b) => b.textContent),
      ).toEqual(['Bob', 'Bobby', 'Person B0B123', 'New person called “bob”'])
      await user.click(within(people).getByRole('button', { name: 'Bobby' }))
      expect(sorted(body(calls))).toEqual({ representation_ids: ['r4', 'r5'], person_id: 'p7' })
      expect(await screen.findByText('Named 2 faces as Bobby.')).toBeInTheDocument()
    })

    it('offers nobody for a new name until its own answer is in', async () => {
      const user = userEvent.setup()
      let answer = () => {}
      const slow = new Promise<void>((resolve) => (answer = resolve))
      const { calls } = open(
        [alikeTwo],
        [
          {
            path: '/api/v1/search',
            respond: async ({ query }) => {
              if (query.get('q') === 'ali') return searched([hit({ display_name: 'Alice' })])
              if (query.get('q') === 'bob') await slow
              return searched([hit({ id: 'p9', display_name: 'Bob', identity_ids: ['i9'] })])
            },
          },
        ],
      )
      await groupOnScreen({ name: '2 faces that look alike' })
      const box = screen.getByLabelText('Who is this?')
      await user.type(box, 'ali')
      await screen.findByRole('button', { name: 'Alice' })

      await user.tripleClick(box)
      await user.keyboard('bob{Enter}{Enter}')

      expect(await screen.findByText('Looking for “bob”…')).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Alice' })).toBeNull()
      expect(screen.queryByRole('button', { name: /New person/ })).toBeNull()
      expect(body(calls)).toBeUndefined()
      answer()
      expect(await screen.findByRole('button', { name: 'Bob' })).toBeEnabled()
    })

    it('shows a few and asks for more letters, and closes when it is left', async () => {
      const user = userEvent.setup()
      const many = Array.from({ length: 9 }, (_, n) =>
        hit({ id: `p${n}`, display_name: `Bob ${n}`, identity_ids: [`i${n}`] }),
      )
      open([alikeTwo], [{ path: '/api/v1/search', respond: searched(many) }])
      await groupOnScreen({ name: '2 faces that look alike' })

      await user.type(screen.getByLabelText('Who is this?'), 'bob')

      expect(await screen.findByRole('button', { name: 'Bob 7' })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Bob 8' })).toBeNull()
      expect(screen.getByText('Type more of the name to see others.')).toBeInTheDocument()
      await user.click(screen.getByRole('checkbox', { name: 'Face 1' }))
      expect(screen.queryByRole('list', { name: /^Give/ })).toBeNull()
      expect(screen.getByLabelText('Who is this?')).toHaveValue('bob')
    })

    it('says so when the people could not be loaded, and a new person can still be made', async () => {
      const user = userEvent.setup()
      open([alikeTwo], [{ path: '/api/v1/search', respond: failure(500, 'INTERNAL', 'Broken.') }])
      await groupOnScreen({ name: '2 faces that look alike' })

      await user.type(screen.getByLabelText('Who is this?'), 'bob')

      expect(await screen.findByRole('alert', {}, { timeout: 5000 })).toHaveTextContent('Broken.')
      expect(screen.getByRole('button', { name: 'New person called “bob”' })).toBeEnabled()
    })
  })

  describe('unclear and ignored faces', () => {
    const IGNORE = `${FACES}/ignore`
    /** The three lists, as the server keeps them: ignoring moves a face, putting back returns it. */
    const lists = (refuse = false): Handler[] => {
      let aside: string[] = []
      const of = (show: string | null) =>
        (show === 'unclear' ? [7] : show === 'clear' ? [1] : [1, 7])
          .filter((n) => aside.includes(`r${n}`) === (show === 'ignored'))
          .map((n) => group(`g${n}`, [face(n)]))
      return [
        {
          path: FACES,
          respond: ({ query }) =>
            listing(of(query.get('show')), {
              total_faces: 2 - aside.length,
              unclear_faces: aside.includes('r7') ? 0 : 1,
              ignored_faces: aside.length,
            }),
        },
        {
          method: 'POST',
          path: IGNORE,
          ...(refuse ? {} : { status: 204 }),
          respond: ({ body: sent }) => {
            if (refuse) return failure(409, 'FACES_CHANGED', 'Nothing was saved.')
            const { representation_ids: ids, ignored } = sent as {
              representation_ids: string[]
              ignored: boolean
            }
            aside = ignored ? [...aside, ...ids] : aside.filter((id) => !ids.includes(id))
            return null
          },
        },
      ]
    }

    it('keeps unclear faces closed until asked for, and reads them only then', async () => {
      const user = userEvent.setup()
      const { calls } = open([], lists())
      const section = await screen.findByRole('button', { name: 'Unclear faces (1)' })

      expect(section).toHaveAttribute('aria-expanded', 'false')
      expect(calls.some((c) => c.query.get('show') === 'unclear')).toBe(false)
      await user.click(section)

      expect(section).toHaveAttribute('aria-expanded', 'true')
      expect(await screen.findAllByRole('group', { name: 'A face on its own' })).toHaveLength(2)
    })

    it('ignores faces, and Undo puts them back', async () => {
      const user = userEvent.setup()
      open([], lists())
      await user.click(await screen.findByRole('button', { name: 'Unclear faces (1)' }))
      const unclear = screen.getByRole('region', { name: 'Unclear faces (1)' })
      const ignore = await within(unclear).findByRole('button', { name: 'Ignore 1 face' })
      await vi.waitFor(() => expect(ignore).toBeEnabled())

      await user.click(ignore)

      expect(await screen.findByText('Ignored 1 face.')).toHaveFocus()
      expect(await screen.findByRole('button', { name: 'Ignored faces (1)' })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /^Unclear faces/ })).toBeNull()

      await user.click(screen.getByRole('button', { name: 'Undo' }))

      expect(await screen.findByText('Put back.')).toBeInTheDocument()
      expect(await screen.findByRole('button', { name: 'Unclear faces (1)' })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /^Ignored faces/ })).toBeNull()
    })

    it('puts a face back from the ignored ones, which cannot be named there', async () => {
      const user = userEvent.setup()
      open([], lists())
      await groupOnScreen({ name: 'A face on its own' })
      await user.click(await screen.findByRole('button', { name: 'Ignore 1 face' }))
      expect(await screen.findByText('Only unclear faces are left.')).toBeInTheDocument()
      await user.click(await screen.findByRole('button', { name: 'Ignored faces (1)' }))

      const section = screen.getByRole('region', { name: 'Ignored faces (1)' })
      const back = await within(section).findByRole('button', { name: /^Put back/ })
      await vi.waitFor(() => expect(back).toBeEnabled())
      expect(within(section).queryByLabelText('Who is this?')).toBeNull()
      await user.click(back)

      expect(await screen.findByText('Put back.')).toBeInTheDocument()
      expect(await screen.findByRole('button', { name: 'Ignore 1 face' })).toBeInTheDocument()
    })

    it('says so when nothing could be ignored', async () => {
      const user = userEvent.setup()
      open([], lists(true))
      await groupOnScreen({ name: 'A face on its own' })

      await user.click(await screen.findByRole('button', { name: 'Ignore 1 face' }))

      expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was saved.')
    })
  })
})

describe('one question at a time', () => {
  beforeEach(() => useUi.setState({ allGroups: false }))
  const title = (name: string) => screen.findByRole('heading', { name })
  const onScreen = () =>
    screen.getAllByRole('group').map((g) => within(g).getAllByRole('checkbox').length)

  it('asks about one group, says how many faces are left and shows who comes next', async () => {
    open([alikeThree, alikeTwo, group('g3', [face(6)])], [
      {
        path: FACES,
        respond: listing([alikeThree, alikeTwo, group('g3', [face(6)])], {
          total_faces: 1210,
          unclear_faces: 6,
        }),
      },
    ])

    const asked = await groupOnScreen({ name: '3 faces that look alike' })

    expect(await title('Who is this?')).toBeInTheDocument()
    expect(asked).toHaveTextContent('from 3 photos and videos')
    expect(onScreen()).toEqual([3]) // no other group, and no box to pick it
    expect(screen.getByText('1,204')).toBeInTheDocument()
    expect(
      screen.getAllByRole('button', { name: /^Go to/ }).map((b) => b.getAttribute('aria-label')),
    ).toEqual(['Go to 2 faces that look alike', 'Go to A face on its own'])
  })

  it('asks whether it is the person suggested, and goes on once they are named', async () => {
    let named = false
    const { calls } = open([], [
      {
        path: FACES,
        respond: () => listing(named ? [alikeTwo] : [group('g1', [face(1), face(2)], BOB), alikeTwo]),
      },
      {
        method: 'POST',
        path: NAME,
        respond: () => {
          named = true
          return { identity_id: 'i8', occurrence_ids: [] }
        },
      },
    ])
    expect(await title('Is this Bob?')).toBeInTheDocument()
    await groupOnScreen({ name: '2 faces that look alike' })

    await userEvent.click(screen.getByRole('button', { name: 'These 2 are Bob' }))

    expect(await title('Who is this?')).toBeInTheDocument()
    expect(sorted(body(calls))).toEqual({ representation_ids: ['r1', 'r2'], identity_id: 'i8' })
    expect(screen.queryByRole('button', { name: 'Skip for now' })).toBeNull() // the last one
  })

  it('puts a skipped group at the back, and the keyboard on the next question', async () => {
    open([alikeThree, alikeTwo, group('g3', [face(6)])])
    await groupOnScreen({ name: '3 faces that look alike' })

    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }))
    expect(onScreen()).toEqual([2])
    expect(document.activeElement).toHaveTextContent('2 faces that look alike')
    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }))
    expect(onScreen()).toEqual([1])
    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }))

    expect(onScreen()).toEqual([3]) // round again, in the order they were skipped
    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }))
    expect(onScreen()).toEqual([2])
  })

  it('goes to a group chosen in the panel, and keeps it while a face is taken out', async () => {
    open([alikeThree, alikeTwo])
    await groupOnScreen({ name: '3 faces that look alike' })

    await userEvent.click(screen.getByRole('button', { name: 'Go to 2 faces that look alike' }))
    await groupOnScreen({ name: '2 faces that look alike' })
    await userEvent.click(screen.getAllByRole('button', { name: 'Not this person' })[0])

    expect(await screen.findByRole('group', { name: 'A face on its own' })).toBeInTheDocument()
    expect(onScreen()).toEqual([1])
    expect(screen.getAllByRole('button', { name: /^Go to/ })).toHaveLength(2)
  })

  it('keeps the question and the typed name when a reload puts another group first', async () => {
    let more = false
    const first = group('g9', [face(8), face(9)], BOB)
    open([], [
      {
        path: FACES,
        respond: () => listing(more ? [first, alikeThree, alikeTwo] : [alikeThree, alikeTwo]),
      },
    ])
    await groupOnScreen({ name: '3 faces that look alike' })
    await userEvent.type(screen.getByLabelText('Who is this?'), 'Zed')

    more = true
    await userEvent.click(screen.getByRole('button', { name: 'Reload the faces' }))

    await vi.waitFor(() =>
      expect(screen.getAllByRole('button', { name: /^Go to/ })).toHaveLength(2),
    )
    expect(onScreen()).toEqual([3])
    expect(screen.getByLabelText('Who is this?')).toHaveValue('Zed')
  })

  it('does not move on while an answer is being saved, and says when that failed', async () => {
    let answer = () => {}
    const waiting = new Promise<void>((resolve) => (answer = resolve))
    open([group('g1', [face(1), face(2)], BOB), alikeThree], [
      {
        method: 'POST',
        path: NAME,
        respond: () => waiting.then(() => failure(409, 'REVISION_CONFLICT', 'Nothing was saved.')),
      },
    ])
    await groupOnScreen({ name: '2 faces that look alike' })

    await userEvent.click(screen.getByRole('button', { name: 'These 2 are Bob' }))

    for (const name of ['Skip for now', /^Go to/, 'Show all groups']) {
      expect(screen.getByRole('button', { name })).toBeDisabled()
    }
    answer()
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(onScreen()).toEqual([2])
    expect(screen.getByRole('button', { name: 'Skip for now' })).toBeEnabled()
  })

  it('names no face that was not scrolled to, and says how many are left out', async () => {
    const margins: (string | undefined)[] = []
    class OnlyFirst {
      private seen: (entries: unknown[]) => void
      static made = 0
      constructor(seen: (entries: unknown[]) => void, options?: { rootMargin?: string }) {
        this.seen = seen
        margins.push(options?.rootMargin)
      }
      observe() {
        OnlyFirst.made += 1
        if (OnlyFirst.made === 1) this.seen([{ isIntersecting: true }])
      }
      disconnect() {}
      unobserve() {}
    }
    vi.stubGlobal('IntersectionObserver', OnlyFirst)
    const { calls } = open([group('g1', [face(1), face(2), face(3)], BOB)])
    await screen.findByText('2 faces are not included yet: scroll to see them first.')

    await userEvent.click(await screen.findByRole('button', { name: 'This is Bob' }))

    await vi.waitFor(() =>
      expect(sorted(body(calls)).representation_ids).toEqual(['r1']),
    )
    expect(margins[0]).toMatch(/-\d+px/) // never counted while behind the answer
  })

  it('reads on before the groups run out, and stops when that fails', async () => {
    const many = (from: number) =>
      Array.from({ length: 20 }, (_, n) => group(`g${from + n}`, [face(from + n)]))
    const { calls } = open([], [
      {
        path: FACES,
        respond: ({ query }) =>
          query.get('offset') === '20'
            ? failure(500, 'INTERNAL', 'Broken.')
            : listing(many(1), { total_groups: 40, total_faces: 40 }),
      },
    ])
    await groupOnScreen({ name: 'A face on its own' })
    const reads = () => calls.filter((c) => c.path === FACES).length
    expect(reads()).toBe(1) // plenty left

    for (let n = 0; n < 12; n += 1) {
      await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }))
    }

    expect(await screen.findByRole('button', { name: 'Show more groups' })).toBeInTheDocument()
    expect(reads()).toBe(2) // asked once, not again and again
  })

  it('shows every group when asked, and remembers that', async () => {
    open([alikeThree, alikeTwo])
    await groupOnScreen({ name: '3 faces that look alike' })

    await userEvent.click(screen.getByRole('button', { name: 'Show all groups' }))

    expect(screen.getByRole('button', { name: 'One question at a time' })).toBeInTheDocument()
    expect(screen.getAllByRole('group')).toHaveLength(2)
    expect(screen.getAllByLabelText('Pick to name with other groups')).toHaveLength(2)
    expect(screen.queryByText('After this one')).toBeNull()
    expect(useUi.getState().allGroups).toBe(true)
  })
})
