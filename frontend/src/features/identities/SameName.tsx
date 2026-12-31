import { useQueries } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { keys } from '@/api/keys'
import type { IdentitySummary } from '@/api/types'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { ObservationFace } from '../FaceCrop'
import type { Found } from './nameInUse'

/**
 * "You already have someone called A. Is this the same person?" Two people can share a name, so
 * this only asks: nothing has been saved, and nothing is until a button is pressed. It can stand
 * inside a form, so its buttons say they do not submit it.
 */
export function SameName({
  name,
  people,
  busy,
  sameNote,
  onSame,
  onDifferent,
  onCancel,
}: {
  name: string
  people: Found[]
  busy: boolean
  /** What "Yes" does, when that needs saying. */
  sameNote?: string
  onSame: (personId: string, identity: IdentitySummary | null) => void
  onDifferent: () => void
  onCancel: () => void
}) {
  const { endpoints } = useBackend()
  const question = useRef<HTMLParagraphElement>(null)
  // The question replaces what was being done, so keyboard and screen reader users land on it.
  useEffect(() => question.current?.focus(), [])
  const identities = useQueries({
    queries: people.map(({ identity_id: id }) => ({
      queryKey: keys.identity(id ?? ''),
      queryFn: () => endpoints.getIdentity(id ?? ''),
      enabled: id !== null,
    })),
  })

  return (
    <div
      role="group"
      aria-label="This name is already used"
      className="flex flex-col gap-3 rounded-md border p-3 text-sm"
    >
      <p ref={question} tabIndex={-1} className="outline-none">
        You already have {people.length > 1 ? `${people.length} people` : 'someone'} called{' '}
        <strong>{name}</strong>
        {people.length > 0 ? '. Is this the same person?' : ', known by name only.'}
      </p>
      <ul className="flex flex-col gap-2">
        {people.map((found, index) => {
          const identity = identities[index]?.data ?? null
          const face = identity?.representative_observation
          const which = people.length > 1 ? ` (${index + 1} of ${people.length})` : ''
          return (
            <li key={found.person_id} className="flex items-center gap-3">
              {face ? (
                <ObservationFace face={face} size={72} label={`${name}'s face${which}`} />
              ) : null}
              <div className="flex flex-col items-start gap-1">
                {found.identity_id === null ? (
                  <span className="text-muted-foreground">The app remembers no face for them.</span>
                ) : null}
                <Button
                  type="button"
                  size="sm"
                  disabled={busy || (found.identity_id !== null && identity === null)}
                  onClick={() => onSame(found.person_id, identity)}
                >
                  Yes, this is {name}
                  {which}
                </Button>
                {identities[index]?.isError ? (
                  <span role="alert" className="text-destructive">
                    This person could not be loaded. Cancel and try again.
                  </span>
                ) : null}
              </div>
            </li>
          )
        })}
      </ul>
      {sameNote && people.length > 0 ? <p className="text-muted-foreground">{sameNote}</p> : null}
      <p className="text-muted-foreground">
        If they are two different people, a longer name, such as one with a surname, makes them
        easier to tell apart.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={busy}
          onClick={onDifferent}
        >
          {people.length > 0 ? 'No, a different person' : 'Use this name anyway'}
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={busy} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  )
}
