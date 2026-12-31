import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { keys } from '@/api/keys'
import type { Suggested } from './types'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { personLabel } from '../identities/label'
import { nameInUse } from '../identities/nameInUse'
import { SameName } from '../identities/SameName'
import { errorMessage } from '../library/messages'
import { usePeopleChoices } from '../source/usePeopleChoices'

/** The most faces the backend names in one change. */
export const NAME_AT_ONCE = 500

const plural = (n: number) => `${n} ${n === 1 ? 'face' : 'faces'}`

/** Who the faces go to, and what to call them in the confirmation. */
type Who = (
  | { identity_id: string }
  | { person_id: string }
  | { new_person_name: string; allow_same_name?: true }
) & {
  label: string
  ids: string[]
}

/**
 * Gives the faces to a person in one all-or-nothing change: the person suggested, anyone in the
 * library, or one new person with a name. If a face changed meanwhile, nothing is saved and this
 * says so. A new person with a name someone already has is asked about first.
 */
export function NameFaces({
  faceIds,
  suggested,
  onNamed,
}: {
  faceIds: string[]
  suggested?: Suggested | null
  /** Told what was saved (the card may be gone by then, so the screen says it). */
  onNamed: (done: string) => void
}) {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const [how, setHow] = useState<'library' | 'new' | null>(null)
  const [target, setTarget] = useState('')
  const [name, setName] = useState('')
  const { choices, query: others } = usePeopleChoices(how === 'library')

  const naming = useMutation({
    // (what was sent is what the confirmation counts, whatever the screen shows by then)
    mutationFn: ({ ids, label: _shownToThePerson, ...who }: Who) =>
      endpoints.nameFaces({ representation_ids: ids, ...who }),
    onSuccess: (_named, { ids, label }) => {
      onNamed(`Named ${plural(ids.length)} as ${label}.`)
      return Promise.all(
        [keys.facesToName, keys.identities, keys.people, ['identity'], ['source'], ['search']].map(
          (queryKey) => queryClient.invalidateQueries({ queryKey }),
        ),
      )
    },
  })

  const inUse = nameInUse(naming.error)
  // The question stands only for the faces it was asked about: ticking one or taking it out ends it.
  const sameName = naming.variables?.ids.join() === faceIds.join() ? inUse : null
  const typed = name.trim()
  const count = plural(faceIds.length)
  if (faceIds.length === 0) {
    return <p className="text-sm text-muted-foreground">Tick at least one face to name it.</p>
  }
  if (faceIds.length > NAME_AT_ONCE) {
    return (
      <p className="text-sm text-muted-foreground">
        {count} are selected. At most {NAME_AT_ONCE} faces can be named at a time: take some out.
      </p>
    )
  }
  const busy = naming.isPending
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {suggested ? (
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() =>
              naming.mutate({
                ids: faceIds,
                identity_id: suggested.identity_id,
                label: personLabel(suggested.identity_id, suggested.person),
              })
            }
          >
            These are {personLabel(suggested.identity_id, suggested.person)}
          </Button>
        ) : null}
        <Button size="sm" variant="outline" onClick={() => setHow('library')}>
          Someone else in the library…
        </Button>
        <Button size="sm" variant="outline" onClick={() => setHow('new')}>
          A new person…
        </Button>
      </div>
      {how === 'library' && choices.length > 0 ? (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-sm">
            Choose a person
            <select
              value={target}
              onChange={(event) => setTarget(event.target.value)}
              className="rounded-md border bg-background px-2 py-1"
            >
              <option value="">Choose a person…</option>
              {choices.map((identity) => (
                <option key={identity.id} value={identity.id}>
                  {personLabel(identity.id, identity.person)}
                </option>
              ))}
            </select>
          </label>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !target}
            onClick={() =>
              naming.mutate({
                ids: faceIds,
                identity_id: target,
                label: personLabel(target, choices.find((c) => c.id === target)?.person),
              })
            }
          >
            Give {count} to this person
          </Button>
          {others.hasNextPage ? (
            <Button
              size="sm"
              variant="outline"
              disabled={others.isFetchingNextPage}
              onClick={() => void others.fetchNextPage()}
            >
              {others.isFetchingNextPage ? 'Loading…' : 'Show more people'}
            </Button>
          ) : null}
        </div>
      ) : null}
      {how === 'new' ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (typed && !busy) {
              naming.mutate({ ids: faceIds, new_person_name: typed, label: typed })
            }
          }}
        >
          <label className="flex flex-col gap-1 text-sm">
            Name of the new person
            <input
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                if (inUse) naming.reset() // (the question was about the name as it was)
              }}
              className="rounded-md border bg-background px-2 py-1"
            />
          </label>
          <Button size="sm" variant="outline" type="submit" disabled={busy || !typed}>
            Name {count}
          </Button>
        </form>
      ) : null}
      {sameName && how === 'new' ? (
        <SameName
          name={typed}
          people={sameName}
          busy={busy}
          onSame={(personId, identity) =>
            naming.mutate({
              ids: faceIds,
              label: identity?.person?.display_name ?? typed, // (typed in another case, perhaps)
              ...(identity ? { identity_id: identity.id } : { person_id: personId }),
            })
          }
          onDifferent={() =>
            naming.mutate({
              ids: faceIds,
              new_person_name: typed,
              allow_same_name: true,
              label: typed,
            })
          }
          onCancel={() => naming.reset()}
        />
      ) : null}
      {naming.isError && !inUse ? (
        <div role="alert" className="flex flex-col items-start gap-1 text-sm text-destructive">
          <p>{errorMessage(naming.error)}</p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void queryClient.invalidateQueries({ queryKey: keys.facesToName })}
          >
            Reload the faces
          </Button>
        </div>
      ) : null}
    </div>
  )
}
