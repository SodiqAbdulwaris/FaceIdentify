import { useInfiniteQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { keys } from '@/api/keys'
import type { FaceToName } from '@/api/types'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { FaceCrop } from '../FaceCrop'
import { useSourceImage } from '../useSourceImage'
import { personLabel } from '../identities/label'
import { errorMessage } from '../library/messages'
import { NameFaces } from './NameFaces'
import { cardKey, type Card } from './types'

const GROUPS_AT_A_TIME = 20
const TILE = 96

/** One per card on screen (the same server group can be on two pages). */
const headingId = (card: Card) => `group-${cardKey(card)}`

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** The same set, with `id` added or removed. */
const toggled = (set: ReadonlySet<string>, id: string): ReadonlySet<string> => {
  const next = new Set(set)
  if (!next.delete(id)) next.add(id)
  return next
}

/**
 * Every unplaced face of the pictures in the library, in groups of lookalikes. A group is only a
 * suggestion drawn on this screen: nothing is saved, and nobody is named, until a person names it.
 * Every face of a group starts selected; "Not this person" takes one out, and it stays on the
 * screen by itself. Faces and groups can also be put together by hand and named in one go.
 */
export function FacesToNamePage() {
  const { endpoints } = useBackend()
  const found = useInfiniteQuery({
    queryKey: keys.facesToName,
    queryFn: ({ pageParam }) => endpoints.facesToName(pageParam, GROUPS_AT_A_TIME),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const next = pages.length * GROUPS_AT_A_TIME
      return next < last.total_groups ? next : undefined
    },
    // Groups are never regrouped under a person's hands: they are read again when the screen is
    // opened, when a naming succeeds or when the person asks.
    staleTime: Infinity,
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
  })
  const [apart, setApart] = useState<ReadonlySet<string>>(new Set()) // taken out of their group
  const [unticked, setUnticked] = useState<ReadonlySet<string>>(new Set())
  const [joined, setJoined] = useState<ReadonlySet<string>>(new Set()) // groups put together

  const [focus, setFocus] = useState<string | null>(null)
  useEffect(() => {
    if (focus) document.getElementById(focus)?.focus()
  }, [focus, apart])

  const pages = found.data?.pages ?? []
  // Pages are read at different moments, so a face can come twice (or a group move): shown once.
  const seen = new Set<string>()
  const cards: Card[] = pages
    .flatMap((page) => page.groups)
    .flatMap((group) => {
      const fresh = group.faces.filter((face) => !seen.has(face.representation_id))
      fresh.forEach((face) => seen.add(face.representation_id))
      // (the faces the server put in the group, so that hiding a repeat does not make a new card)
      const origin = group.faces.map((face) => face.representation_id).join('+')
      const inside = fresh.filter((face) => !apart.has(face.representation_id))
      return [
        ...(inside.length > 0
          ? [{ id: group.id, suggested: group.suggested, faces: inside, origin }]
          : []),
        ...fresh
          .filter((face) => apart.has(face.representation_id))
          .map((face) => ({
            id: `alone-${face.representation_id}`,
            suggested: null,
            faces: [face],
            origin: face.representation_id,
          })),
      ]
    })
  const ticked = (card: Card) => card.faces.filter((f) => !unticked.has(f.representation_id))
  const together = cards.filter((card) => joined.has(cardKey(card)))
  const first = pages[0]

  return (
    <section className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-semibold">Faces to name</h1>
        <Button
          size="sm"
          variant="outline"
          disabled={found.isFetching}
          onClick={() => void found.refetch()}
        >
          Reload the faces
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">
        These faces were not matched to anyone automatically. Faces that look alike are grouped here
        as a suggestion only: nothing is saved, and nobody is named, until you name them. A
        similarity score says how close two faces look to the model; it is not the probability that
        they are the same person, so check each group before you name it.
      </p>
      {found.isPending ? <p className="text-muted-foreground">Loading…</p> : null}
      {found.isError ? (
        <p role="alert" className="text-destructive">
          The faces to name could not be loaded: {errorMessage(found.error)}
        </p>
      ) : null}
      {first && first.total_faces === 0 ? (
        <div className="rounded-lg border border-dashed p-10 text-center text-muted-foreground">
          <p className="font-medium text-foreground">No faces to name</p>
          <p>Faces the app is unsure about appear here once pictures have been processed.</p>
        </div>
      ) : null}
      {first && first.total_faces > first.grouped_faces ? (
        <p role="status" className="text-sm text-muted-foreground">
          Showing groups for {first.grouped_faces} of {first.total_faces} faces. Naming some brings
          the rest into view.
        </p>
      ) : null}
      {together.length > 0 ? (
        <div
          role="region"
          aria-label="Naming picked groups together"
          className="sticky top-0 z-10 flex flex-col gap-2 rounded-md border bg-background p-3 shadow-sm"
        >
          <p className="font-medium">
            {plural(together.length, 'group', 'groups')} picked:{' '}
            {plural(together.flatMap(ticked).length, 'face', 'faces')} will be named together
          </p>
          <NameFaces faceIds={together.flatMap(ticked).map((f) => f.representation_id)} />
        </div>
      ) : null}
      <ul className="flex flex-col gap-3">
        {cards.map((card) => (
          <li key={cardKey(card)}>
            <GroupCard
              card={card}
              unticked={unticked}
              picked={joined.has(cardKey(card))}
              onPick={() => setJoined(toggled(joined, cardKey(card)))}
              onTick={(id) => setUnticked(toggled(unticked, id))}
              onUnseen={(id) => setUnticked((now) => new Set(now).add(id))}
              onTakeOut={(id) => {
                setApart(new Set(apart).add(id))
                setFocus(headingId(card)) // the button goes away: keep the keyboard in the card
              }}
              selected={ticked(card).map((f) => f.representation_id)}
            />
          </li>
        ))}
      </ul>
      {found.hasNextPage ? (
        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            disabled={found.isFetchingNextPage}
            onClick={() => void found.fetchNextPage()}
          >
            {found.isFetchingNextPage ? 'Loading…' : 'Show more groups'}
          </Button>
          <span className="text-sm text-muted-foreground">
            Showing {pages.reduce((n, page) => n + page.groups.length, 0)} of {first?.total_groups}{' '}
            groups
          </span>
        </div>
      ) : null}
    </section>
  )
}

function GroupCard({
  card,
  unticked,
  picked,
  selected,
  onPick,
  onTick,
  onUnseen,
  onTakeOut,
}: {
  card: Card
  unticked: ReadonlySet<string>
  picked: boolean
  selected: string[]
  onPick: () => void
  onTick: (id: string) => void
  onUnseen: (id: string) => void
  onTakeOut: (id: string) => void
}) {
  const alone = card.faces.length === 1
  const title = alone ? 'A face on its own' : `${card.faces.length} faces that look alike`
  const id = headingId(card)
  return (
    <div role="group" aria-labelledby={id} className="flex flex-col gap-3 rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <h2 id={id} tabIndex={-1} className="font-medium outline-none">
          {title}
        </h2>
        {card.suggested ? (
          <span className="text-sm text-muted-foreground">
            {`Suggested: ${personLabel(card.suggested.identity_id, card.suggested.person)}`}
          </span>
        ) : null}
        <label className="ml-auto flex items-center gap-2 text-sm">
          <input type="checkbox" checked={picked} onChange={onPick} />
          Pick to name with other groups
        </label>
      </div>
      <ul className="flex flex-wrap gap-3">
        {card.faces.map((face, index) => (
          <li key={face.representation_id}>
            <Tile
              face={face}
              position={index + 1}
              ticked={!unticked.has(face.representation_id)}
              canTakeOut={!alone}
              scored={card.suggested !== null}
              onTick={() => onTick(face.representation_id)}
              onUnseen={() => onUnseen(face.representation_id)}
              onTakeOut={() => onTakeOut(face.representation_id)}
            />
          </li>
        ))}
      </ul>
      {picked ? (
        <p className="text-sm text-muted-foreground">
          Picked: it is named with the other picked groups, above.
        </p>
      ) : (
        <NameFaces faceIds={selected} suggested={card.suggested} />
      )}
    </div>
  )
}

function Tile({
  face,
  position,
  ticked,
  canTakeOut,
  scored,
  onTick,
  onUnseen,
  onTakeOut,
}: {
  face: FaceToName
  position: number
  ticked: boolean
  canTakeOut: boolean
  scored: boolean // the score is to the person suggested for this card, if it has one
  onTick: () => void
  onUnseen: () => void
  onTakeOut: () => void
}) {
  const [unseen, setUnseen] = useState(false)
  return (
    <div className="flex w-28 flex-col items-start gap-1">
      <OnScreen size={TILE}>
        <Crop
          face={face}
          onUnseen={() => {
            setUnseen(true)
            onUnseen()
          }}
        />
      </OnScreen>
      {unseen ? (
        <span role="alert" className="text-xs text-destructive">
          Its picture could not be loaded, so it is not ticked.
        </span>
      ) : null}
      <label className="flex items-center gap-1 text-sm">
        <input type="checkbox" checked={ticked} onChange={onTick} />
        Face {position}
      </label>
      {scored && face.similarity !== null ? (
        <span className="text-xs text-muted-foreground">
          similarity score {face.similarity.toFixed(2)}
        </span>
      ) : null}
      {canTakeOut ? (
        <Button size="xs" variant="outline" onClick={onTakeOut}>
          Not this person
        </Button>
      ) : null}
    </div>
  )
}

/** The face's crop. A face whose picture cannot be shown is not named unseen: it starts unticked. */
function Crop({ face, onUnseen }: { face: FaceToName; onUnseen: () => void }) {
  const { isError } = useSourceImage(face.source_id)
  useEffect(() => {
    if (isError) onUnseen()
    // oxlint-disable-next-line react/exhaustive-deps -- once, when the picture fails
  }, [isError])
  return (
    <FaceCrop
      sourceId={face.source_id}
      box={face.bounding_box}
      size={TILE}
      label="A face to name"
      onFail={onUnseen}
    />
  )
}

/** Loads its picture only once it is near the screen: a face crop loads its whole original. */
function OnScreen({ size, children }: { size: number; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  // Where there is no observer (a test, an old engine) everything counts as on screen.
  const [near, setNear] = useState(typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    const element = box.current
    if (near || !element) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) setNear(true)
      },
      { rootMargin: '300px' },
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [near])
  return (
    <div ref={box} style={{ width: size, height: size }}>
      {near ? children : null}
    </div>
  )
}
