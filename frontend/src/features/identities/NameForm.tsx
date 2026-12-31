import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { ApiError } from '@/api/client'
import { keys } from '@/api/keys'
import type { IdentitySummary } from '@/api/types'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { errorMessage } from '../library/messages'
import { nameInUse } from './nameInUse'
import { SameName } from './SameName'
import { useMerge } from './useMerge'

type Save = {
  displayName: string
  /** The name is shared with a different person. */
  allowSame?: boolean
  /** The person known by name only that this is. */
  joins?: string
}

/**
 * Name an unnamed person, or rename a named one. Naming creates the person and links them in one
 * step on the backend; renaming carries the revision that was shown, so a change made elsewhere is
 * reported rather than overwritten. A name someone already has is asked about first: the same
 * person is merged into them, a different one keeps the shared name.
 */
export function NameForm({ identity }: { identity: IdentitySummary }) {
  const identityId = identity.id
  const person = identity.person ?? null
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState('')

  const save = useMutation({
    mutationFn: ({ displayName, allowSame, joins }: Save) =>
      joins
        ? endpoints.assignIdentity(joins, identityId)
        : person
          ? endpoints.renamePerson(person.id, displayName, person.revision, allowSame)
          : endpoints.nameIdentity(identityId, displayName, allowSame),
    onSuccess: () => setEditing(false),
    // A name appears on every screen that shows this person, so refresh them all, win or lose.
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.identity(identityId) }),
        queryClient.invalidateQueries({ queryKey: keys.identities }),
        queryClient.invalidateQueries({ queryKey: keys.people }),
        queryClient.invalidateQueries({ queryKey: ['source'] }),
      ]),
  })

  const merge = useMerge(identity)
  const sameName = nameInUse(save.error)
  // Someone who has a name already cannot also become a person known by name only.
  const choices = sameName?.filter((found) => found.identity_id !== null || !person) ?? []

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (name.trim()) save.mutate({ displayName: name.trim() })
  }

  if (!editing) {
    return (
      <Button
        variant="outline"
        className="self-start"
        onClick={() => {
          save.reset()
          merge.reset()
          setName(person?.display_name ?? '')
          setEditing(true)
        }}
      >
        {person ? 'Rename' : 'Name this person'}
      </Button>
    )
  }

  const conflict = save.error instanceof ApiError && save.error.code === 'PERSON_REVISION_CONFLICT'
  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <label className="flex flex-col gap-1 text-sm font-medium">
        {person ? 'New name' : 'Name'}
        <input
          autoFocus
          value={name}
          maxLength={200}
          onChange={(event) => {
            setName(event.target.value)
            if (sameName) save.reset() // (the question was about the name as it was)
          }}
          className="rounded-md border bg-background px-3 py-2 text-base font-normal"
        />
      </label>
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending || !name.trim()}>
          {save.isPending ? 'Saving…' : 'Save name'}
        </Button>
        <Button type="button" variant="outline" onClick={() => setEditing(false)}>
          Cancel
        </Button>
      </div>
      {sameName ? (
        <SameName
          name={name.trim()}
          people={choices}
          busy={merge.isPending}
          sameNote="Yes puts every face shown here with them. That cannot be undone from here."
          onSame={(personId, survivor) =>
            survivor
              ? merge.mutate(survivor)
              : save.mutate({ displayName: name.trim(), joins: personId })
          }
          onDifferent={() => save.mutate({ displayName: name.trim(), allowSame: true })}
          onCancel={() => save.reset()}
        />
      ) : null}
      {merge.isError ? (
        <p role="alert" className="text-sm text-destructive">
          They could not be put together: {errorMessage(merge.error)}
        </p>
      ) : null}
      {save.isError && !sameName ? (
        <p role="alert" className="text-sm text-destructive">
          {conflict
            ? 'This name was changed somewhere else. The latest name is now shown; try again.'
            : `The name could not be saved: ${errorMessage(save.error)}`}
        </p>
      ) : null}
    </form>
  )
}
