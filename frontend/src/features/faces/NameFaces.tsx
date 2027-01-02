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
import { PersonFace, WhoIsThis } from './WhoIsThis'

/** The most faces the backend names in one change. */
export const NAME_AT_ONCE = 500

/** Marks the saving of an answer, so that a screen can wait for how it went. */
export const ANSWERING = 'answering-faces'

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
  large = false,
  suggested,
  onNamed,
}: {
  faceIds: string[]
  /** It is the one question on the screen. */
  large?: boolean
  suggested?: Suggested | null
  /** Told what was saved (the card may be gone by then, so the screen says it). */
  onNamed: (done: string) => void
}) {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const naming = useMutation({
    mutationKey: [ANSWERING],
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
  if (faceIds.length === 0) {
    return <p className="text-sm text-muted-foreground">Tick at least one face to name it.</p>
  }
  if (faceIds.length > NAME_AT_ONCE) {
    return (
      <p className="text-sm text-muted-foreground">
        {plural(faceIds.length)} are selected. At most {NAME_AT_ONCE} faces can be named at a time: take some out.
      </p>
    )
  }
  const busy = naming.isPending
  return (
    <div className="flex flex-col gap-2">
      {suggested ? (
        <div className="flex items-center gap-2">
          <PersonFace identityId={suggested.identity_id} />
          <Button
            size={large ? 'lg' : 'sm'}
            variant={large ? 'default' : 'outline'}
            disabled={busy}
            onClick={() =>
              naming.mutate({
                ids: faceIds,
                identity_id: suggested.identity_id,
                label: personLabel(suggested.identity_id, suggested.person),
              })
            }
          >
            {faceIds.length === 1 ? 'This is' : large ? `These ${faceIds.length} are` : 'These are'}{' '}
            {personLabel(suggested.identity_id, suggested.person)}
          </Button>
        </div>
      ) : null}
      <WhoIsThis
        name={name}
        large={large}
        giving={plural(faceIds.length)}
        busy={busy}
        onName={(next) => {
          setName(next)
          if (inUse) naming.reset() // (the question was about the name as it was)
        }}
        onPerson={({ label, ...who }) => naming.mutate({ ids: faceIds, label, ...who })}
        onNew={() => naming.mutate({ ids: faceIds, new_person_name: typed, label: typed })}
      />
      {sameName ? (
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
