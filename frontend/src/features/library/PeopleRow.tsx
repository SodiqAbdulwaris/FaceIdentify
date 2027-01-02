import { useEffect } from 'react'
import { Link } from 'react-router'
import { ObservationFace } from '../FaceCrop'
import { usePeopleChoices } from '../source/usePeopleChoices'

const MOST = 6
// shortcut: named people behind 250 newer unnamed ones are not found, until the API can list only
// the named ones.
const PAGES = 5

/** A few of the named people, as the quickest way to somebody's photos. */
export function PeopleRow() {
  const { choices, query } = usePeopleChoices(true)
  const named = choices.filter((who) => who.person && who.representative_observation)
  const { hasNextPage, isFetching, isError, fetchNextPage } = query
  const more = named.length < MOST && (query.data?.pages.length ?? PAGES) < PAGES
  useEffect(() => {
    if (more && hasNextPage && !isFetching && !isError) void fetchNextPage()
  }, [more, hasNextPage, isFetching, isError, fetchNextPage])
  if (named.length === 0) return null
  return (
    <ul aria-label="People in your library" className="grid grid-cols-6 gap-3">
      {named.slice(0, MOST).map((who) => (
        <li key={who.id} className="min-w-0">
          <Link to={`/identities/${who.id}`} className="group flex max-w-36 flex-col gap-1 rounded-lg">
            <ObservationFace face={who.representative_observation!} size="fill" label="" />
            <span className="truncate group-hover:underline">{who.person!.display_name}</span>
          </Link>
        </li>
      ))}
    </ul>
  )
}
