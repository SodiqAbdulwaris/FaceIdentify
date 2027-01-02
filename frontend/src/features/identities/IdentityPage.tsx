import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError } from '@/api/client'
import { keys } from '@/api/keys'
import { Panel, PanelBack } from '@/app/Panel'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { clock } from '@/lib/utils'
import { CopyOut, type Originals } from '../CopyOut'
import { ObservationFace } from '../FaceCrop'
import { FaceCorrection } from '../source/FaceCorrection'
import { errorMessage } from '../library/messages'
import { ForgetControl } from './ForgetControl'
import { MergeControl } from './MergeControl'
import { NameForm } from './NameForm'
import { SplitControl } from './SplitControl'
import { appearanceLink, personLabel } from './label'

export function IdentityPage() {
  const { identityId = '' } = useParams()
  // Its own page for each person: a merge goes straight to the other one, and an open form or the
  // faces ticked here must not come along.
  return <OnePerson key={identityId} identityId={identityId} />
}

function OnePerson({ identityId }: { identityId: string }) {
  const { endpoints } = useBackend()

  const [chosen, setChosen] = useState<string[]>([])
  const person = useQuery({
    queryKey: keys.identity(identityId),
    queryFn: () => endpoints.getIdentity(identityId),
    retry: false,
  })
  const appearances = useInfiniteQuery({
    queryKey: keys.identityOccurrences(identityId),
    queryFn: ({ pageParam }) => endpoints.identityOccurrences(identityId, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.page.next_cursor ?? undefined,
    enabled: person.isSuccess,
  })

  const findPhotos = async (stopped: () => boolean): Promise<Originals> => {
    const photos = new Map<string, string>()
    const videos = new Set<string>()
    let cursor: string | undefined
    do {
      const page = await endpoints.identityOccurrences(identityId, cursor)
      for (const { source_id, source_display_name, source_type, source_recycled } of page.items) {
        if (source_recycled) continue
        if (source_type === 'IMAGE') photos.set(source_id, source_display_name)
        if (source_type === 'VIDEO') videos.add(source_id)
      }
      cursor = page.page.next_cursor ?? undefined
    } while (cursor !== undefined && !stopped())
    return { items: [...photos].map(([id, name]) => ({ id, name })), videos: videos.size }
  }

  if (person.isError) {
    const notFound = person.error instanceof ApiError && person.error.code === 'IDENTITY_NOT_FOUND'
    return (
      <section className="flex flex-col gap-2">
        <Panel>
          <h1>
            {notFound ? 'This person is not in your library' : 'This person could not be loaded'}
          </h1>
        </Panel>
        {notFound ? null : <p role="alert">{errorMessage(person.error)}</p>}
        <Link to="/identities" className="text-primary underline">
          Back to people
        </Link>
      </section>
    )
  }
  if (person.isPending) return <p className="text-muted-foreground">Loading…</p>

  const label = personLabel(identityId, person.data.person)
  const items = appearances.data?.pages.flatMap((page) => page.items) ?? []
  const { occurrence_count: count, source_count: sources } = person.data

  return (
    <section className="flex flex-col gap-4">
      <Panel>
        <PanelBack to="/identities">People</PanelBack>
        {person.data.representative_observation ? (
          <div className="w-3/5">
            <ObservationFace face={person.data.representative_observation} size="fill" label="" />
          </div>
        ) : null}
        <h1 className="break-words">{label}</h1>
        <p className="text-pretty">
          Appears {count === 1 ? 'once' : `${count} times`} in {sources}{' '}
          {sources === 1 ? 'image, video or camera' : 'images, videos and cameras'}.
          {person.data.person ? '' : ' Nobody has named this person yet.'}
        </p>
      </Panel>
      <NameForm identity={person.data} />
      <MergeControl identity={person.data} />
      <ForgetControl identity={person.data} />

      <h2 className="font-medium">Where this person appears</h2>
      <CopyOut label="Copy these photos to a folder" find={findPhotos} />
      {appearances.isPending ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
      {appearances.isError ? (
        <p role="alert" className="text-sm text-destructive">
          The appearances could not be loaded: {errorMessage(appearances.error)}
        </p>
      ) : null}
      {appearances.isSuccess && items.length === 0 ? (
        <p className="text-sm text-muted-foreground">No appearances to show.</p>
      ) : null}

      <SplitControl
        identity={person.data}
        selected={chosen}
        onAdd={(ids) => setChosen((now) => [...new Set([...now, ...ids])])}
        onDone={() => setChosen([])}
      />

      {items.length > 0 ? (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(14rem,1fr))] gap-3">
          {items.map((occurrence, index) => {
            const face = occurrence.representative_observation
            return (
              <li key={occurrence.id}>
                <Link
                  to={appearanceLink(occurrence)}
                  className="flex items-center gap-3 rounded-lg border bg-card p-3 hover:bg-accent/40"
                >
                  {face ? (
                    <ObservationFace
                      face={face}
                      label={`${label} in ${occurrence.source_display_name}`}
                    />
                  ) : (
                    <div className="size-24 shrink-0 rounded-md bg-muted" aria-hidden="true" />
                  )}
                  <span className="min-w-0 break-words text-sm font-medium">
                    {occurrence.source_type === 'CAMERA' ? 'Camera: ' : ''}
                    {occurrence.source_display_name}
                    {occurrence.start_ms === null ? null : (
                      <span className="block text-xs font-normal text-muted-foreground">
                        {occurrence.source_type === 'CAMERA'
                          ? new Date(occurrence.start_ms).toLocaleString()
                          : `at ${clock(occurrence.start_ms)}`}
                      </span>
                    )}
                    {occurrence.source_recycled ? (
                      <span className="block text-xs font-normal text-muted-foreground">
                        From an image in the recycle bin
                      </span>
                    ) : null}
                  </span>
                </Link>
                <div className="mt-1 flex flex-col gap-1">
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={chosen.includes(occurrence.id)}
                      onChange={(event) =>
                        setChosen((now) =>
                          event.target.checked
                            ? [...now, occurrence.id]
                            : now.filter((id) => id !== occurrence.id),
                        )
                      }
                    />
                    Not {label}: choose this face{' '}
                    <span className="sr-only">
                      in {occurrence.source_display_name}, appearance {index + 1}
                    </span>
                  </label>
                  <FaceCorrection face={{ occurrence, label }} />
                </div>
              </li>
            )
          })}
        </ul>
      ) : null}

      {appearances.hasNextPage ? (
        <Button
          variant="outline"
          className="self-center"
          disabled={appearances.isFetchingNextPage}
          onClick={() => void appearances.fetchNextPage()}
        >
          {appearances.isFetchingNextPage ? 'Loading…' : 'Load more'}
        </Button>
      ) : null}
    </section>
  )
}
