import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { keys } from '@/api/keys'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { ObservationFace } from '../FaceCrop'
import { personLabel } from '../identities/label'
import { errorMessage } from '../library/messages'
import { usePeopleChoices } from '../source/usePeopleChoices'

const MOST = 8

type Person = ({ identity_id: string } | { person_id: string }) & { label: string }

/**
 * One box for "who is this?": the people in the library whose name has what is typed, then a new
 * person with that name. Enter goes to the first choice and never saves by itself, so half a name
 * does not become a person.
 */
export function WhoIsThis({
  name,
  large = false,
  giving,
  busy,
  onName,
  onPerson,
  onNew,
}: {
  name: string
  large?: boolean // (the question is already the title above it)
  giving: string // what they are given: "2 faces"
  busy: boolean
  onName: (name: string) => void
  onPerson: (person: Person) => void
  onNew: () => void
}) {
  const { endpoints } = useBackend()
  const [open, setOpen] = useState(false)
  const list = useRef<HTMLUListElement>(null)
  const typed = name.trim()
  const found = useQuery({
    queryKey: keys.peopleSearch(typed),
    queryFn: () => endpoints.searchPeople(typed),
    enabled: open && typed !== '',
  })
  const { choices, query: everyone } = usePeopleChoices(open && typed === '')
  const people: Person[] =
    typed === ''
      ? choices.map((i) => ({ identity_id: i.id, label: personLabel(i.id, i.person) }))
      : [
          ...(found.data?.results.people ?? []).map((p) => ({
            ...(p.identity_ids.length > 0 ? { identity_id: p.identity_ids[0] } : { person_id: p.id }),
            label: p.display_name,
          })),
          ...(found.data?.results.identities ?? []).map((i) => ({
            identity_id: i.id,
            label: i.label,
          })),
        ]
  // Nobody can be picked until this name's own answer is in: not the people of the name before it,
  // and not a new person who may turn out to exist.
  const looking = typed !== '' && found.isPending
  const failed = typed === '' ? everyone.error : found.error

  return (
    <div
      className={`flex flex-col gap-1 ${large ? '' : 'max-w-sm'}`}
      onFocus={() => setOpen(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        <span className={large ? 'sr-only' : undefined}>Who is this?</span>
        <input
          value={name}
          maxLength={200}
          autoComplete="off"
          placeholder="Type a name"
          onChange={(event) => onName(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' && event.key !== 'ArrowDown') return
            event.preventDefault()
            list.current?.querySelector('button')?.focus()
          }}
          className={`rounded-lg border bg-card ${large ? 'px-4 py-3 text-lg' : 'px-3 py-2 text-base'}`}
        />
      </label>
      {open && looking ? (
        <p role="status" className="text-sm text-muted-foreground">
          Looking for “{typed}”…
        </p>
      ) : null}
      {open && !looking && (typed !== '' || people.length > 0) ? (
        <ul
          ref={list}
          aria-label={`Give ${giving} to`}
          className={`flex flex-col gap-1 ${large ? 'max-h-[40vh] overflow-y-auto p-1' : ''}`}
        >
          <li aria-hidden className="text-sm text-muted-foreground">
            Give {giving} to:
          </li>
          {people.slice(0, MOST).map((person) => (
            <li key={'identity_id' in person ? person.identity_id : person.person_id}>
              <Button
                size="sm"
                variant="outline"
                className="h-auto w-full justify-start gap-2 py-1"
                disabled={busy}
                onClick={() => onPerson(person)}
              >
                {'identity_id' in person ? <PersonFace identityId={person.identity_id} /> : null}
                {person.label}
              </Button>
            </li>
          ))}
          {people.length > MOST ? (
            <li className="text-sm text-muted-foreground">Type more of the name to see others.</li>
          ) : null}
          {typed !== '' ? (
            <li>
              <Button
                size="sm"
                variant="outline"
                className="h-auto w-full justify-start py-1.5"
                disabled={busy}
                onClick={onNew}
              >
                New person called “{typed}”
              </Button>
            </li>
          ) : null}
        </ul>
      ) : null}
      {open && failed ? (
        <p role="alert" className="text-sm text-destructive">
          The people in your library could not be loaded: {errorMessage(failed)}
        </p>
      ) : null}
    </div>
  )
}

/** A small picture of someone in the library, to tell people apart by more than a name. */
export function PersonFace({ identityId }: { identityId: string }) {
  const { endpoints } = useBackend()
  const identity = useQuery({
    queryKey: keys.identity(identityId),
    queryFn: () => endpoints.getIdentity(identityId),
  })
  const face = identity.data?.representative_observation
  return face ? <ObservationFace face={face} size={32} label="" /> : null
}
