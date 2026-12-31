import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { failure, page, renderApp } from '@/test/harness'
import { identity, occurrence } from '@/test/fixtures'

const PERSON = '/api/v1/identities/i1'
const alice = { id: 'p1', display_name: 'Alice', revision: 1 }
const summary = (over: Record<string, unknown> = {}) => ({
  id: 'p1',
  display_name: 'Alice',
  revision: 1,
  identity_count: 1,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  ...over,
})

describe('naming a person', () => {
  it('creates the person with the typed name, then shows the name everywhere', async () => {
    const user = userEvent.setup()
    let named = false
    const { calls } = renderApp('/identities/i1', [
      { path: PERSON, respond: () => identity({ person: named ? alice : null }) },
      { path: `${PERSON}/occurrences`, respond: page([occurrence()]) },
      { path: /\/media$/, respond: 'bytes' },
      {
        method: 'POST',
        path: '/api/v1/people',
        respond: () => {
          named = true
          return summary()
        },
      },
    ])

    expect(await screen.findByRole('heading', { name: 'Person I1' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Name this person' }))
    await user.type(screen.getByRole('textbox', { name: 'Name' }), '  Alice ')
    await user.click(screen.getByRole('button', { name: 'Save name' }))

    expect(await screen.findByRole('heading', { name: 'Alice' })).toBeInTheDocument()
    expect(screen.queryByText(/Nobody has named this person yet/)).toBeNull()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      display_name: 'Alice',
      identity_id: 'i1',
    })
    expect(screen.getByRole('button', { name: 'Rename' })).toBeInTheDocument()
  })

  it('does not save an empty name', async () => {
    const user = userEvent.setup()
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity() },
      { path: `${PERSON}/occurrences`, respond: page([]) },
    ])

    await user.click(await screen.findByRole('button', { name: 'Name this person' }))
    await user.type(screen.getByRole('textbox', { name: 'Name' }), '   ')

    expect(screen.getByRole('button', { name: 'Save name' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('button', { name: 'Name this person' })).toBeInTheDocument()
  })

  it('says so when the name could not be saved, and keeps the form', async () => {
    const user = userEvent.setup()
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity() },
      { path: `${PERSON}/occurrences`, respond: page([]) },
      {
        method: 'POST',
        path: '/api/v1/people',
        respond: () => failure(409, 'IDENTITY_ALREADY_NAMED', 'The identity already has a person.'),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Name this person' }))
    await user.type(screen.getByRole('textbox', { name: 'Name' }), 'Bob')
    await user.click(screen.getByRole('button', { name: 'Save name' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The name could not be saved: The identity already has a person.',
    )
    expect(screen.getByRole('textbox', { name: 'Name' })).toHaveValue('Bob')
  })
})

describe('a name someone already has', () => {
  const taken = (people: unknown[]) =>
    failure(409, 'PERSON_NAME_IN_USE', 'Someone already has this name.', { people })
  const other = { person_id: 'p1', identity_id: 'i2' }
  const base = (more: Parameters<typeof renderApp>[1]) => [
    { path: PERSON, respond: identity() },
    { path: `${PERSON}/occurrences`, respond: page([occurrence()]) },
    { path: '/api/v1/identities/i2', respond: identity({ id: 'i2', revision: 4, person: alice }) },
    { path: '/api/v1/identities/i2/occurrences', respond: page([]) },
    { path: /\/media$/, respond: 'bytes' as const },
    ...more,
  ]
  const type = async (user: ReturnType<typeof userEvent.setup>, name: string) => {
    await user.click(await screen.findByRole('button', { name: 'Name this person' }))
    await user.type(screen.getByRole('textbox', { name: 'Name' }), name)
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    return screen.findByRole('group', { name: 'This name is already used' })
  }

  it('asks, and "yes" puts both together and shows that person with no form left open', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp(
      '/identities/i1',
      base([
        { method: 'POST', path: '/api/v1/people', respond: () => taken([other]) },
        {
          method: 'POST',
          path: '/api/v1/identities/merge',
          respond: identity({ id: 'i2', revision: 5, person: alice }),
        },
      ]),
    )

    const question = await type(user, 'Alice')
    expect(question).toHaveTextContent(
      'You already have someone called Alice. Is this the same person?',
    )
    expect(within(question).getByText(/You already have/)).toHaveFocus()
    expect(question).toHaveTextContent('That cannot be undone from here.')
    const yes = within(question).getByRole('button', { name: 'Yes, this is Alice' })
    await waitFor(() => expect(yes).toBeEnabled())
    await user.click(yes)

    expect(await screen.findByRole('heading', { name: 'Alice' })).toBeInTheDocument()
    expect(calls.find((c) => c.path.endsWith('/merge'))?.body).toEqual({
      identities: [
        { id: 'i1', revision: 1 },
        { id: 'i2', revision: 4 },
      ],
      preferred_identity_id: 'i2',
    })
    expect(screen.queryByRole('group', { name: 'This name is already used' })).toBeNull()
    expect(screen.queryByRole('textbox')).toBeNull()
  })

  it('"a different person" saves the shared name', async () => {
    const user = userEvent.setup()
    let asked = false
    const { calls } = renderApp(
      '/identities/i1',
      base([
        {
          method: 'POST',
          path: '/api/v1/people',
          respond: () => {
            if (asked) return summary()
            asked = true
            return taken([other])
          },
        },
      ]),
    )

    const question = await type(user, 'Alice')
    await user.click(within(question).getByRole('button', { name: 'No, a different person' }))

    await waitFor(() => expect(screen.queryByRole('textbox')).toBeNull())
    expect(calls.filter((c) => c.method === 'POST').at(-1)?.body).toEqual({
      display_name: 'Alice',
      identity_id: 'i1',
      allow_same_name: true,
    })
  })

  it('goes away on cancel or when the name is changed, and nothing is sent', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp(
      '/identities/i1',
      base([{ method: 'POST', path: '/api/v1/people', respond: () => taken([other]) }]),
    )

    const question = await type(user, 'Alice')
    await user.click(within(question).getByRole('button', { name: 'Cancel' }))
    await waitFor(() =>
      expect(screen.queryByRole('group', { name: 'This name is already used' })).toBeNull(),
    )
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    await screen.findByRole('group', { name: 'This name is already used' })
    await user.type(screen.getByRole('textbox', { name: 'Name' }), ' Smith')

    await waitFor(() =>
      expect(screen.queryByRole('group', { name: 'This name is already used' })).toBeNull(),
    )
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(2) // (the two questions)
  })

  it('gives this face to someone who was known by name only', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp(
      '/identities/i1',
      base([
        {
          method: 'POST',
          path: '/api/v1/people',
          respond: () => taken([{ person_id: 'p1', identity_id: null }]),
        },
        { method: 'POST', path: '/api/v1/people/p1/assign-identity', respond: summary() },
      ]),
    )

    const question = await type(user, 'Alice')
    expect(question).toHaveTextContent('The app remembers no face for them.')
    await user.click(within(question).getByRole('button', { name: 'Yes, this is Alice' }))

    await waitFor(() => expect(screen.queryByRole('textbox')).toBeNull())
    expect(calls.find((c) => c.path.endsWith('/assign-identity'))?.body).toEqual({
      identity_id: 'i1',
    })
  })
})

describe('renaming a person', () => {
  it('sends the revision that was shown', async () => {
    const user = userEvent.setup()
    const { calls } = renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ person: alice }) },
      { path: `${PERSON}/occurrences`, respond: page([]) },
      { method: 'PATCH', path: '/api/v1/people/p1', respond: summary({ revision: 2 }) },
    ])

    expect(await screen.findByRole('heading', { name: 'Alice' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Rename' }))
    const box = screen.getByRole('textbox', { name: 'New name' })
    expect(box).toHaveValue('Alice')
    await user.clear(box)
    await user.type(box, 'Alicia')
    await user.click(screen.getByRole('button', { name: 'Save name' }))

    await screen.findByRole('button', { name: 'Rename' })
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({
      display_name: 'Alicia',
      expected_revision: 1,
    })
  })

  it('tells the user when the name was changed somewhere else', async () => {
    const user = userEvent.setup()
    renderApp('/identities/i1', [
      { path: PERSON, respond: identity({ person: alice }) },
      { path: `${PERSON}/occurrences`, respond: page([]) },
      {
        method: 'PATCH',
        path: '/api/v1/people/p1',
        respond: () => failure(409, 'PERSON_REVISION_CONFLICT', 'conflict'),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Rename' }))
    await user.type(screen.getByRole('textbox', { name: 'New name' }), 'x')
    await user.click(screen.getByRole('button', { name: 'Save name' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This name was changed somewhere else.',
    )
  })
})
