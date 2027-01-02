import { useInfiniteQuery, useIsMutating, useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { keys } from '@/api/keys'
import type { FaceToName, ShownFaces } from '@/api/types'
import { BigNumber, Panel } from '@/app/Panel'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { useUi } from '@/state/ui'
import { ObservationFace } from '../FaceCrop'
import { personLabel } from '../identities/label'
import { errorMessage } from '../library/messages'
import { ANSWERING, NAME_AT_ONCE, NameFaces } from './NameFaces'
import type { Card } from './types'

const GROUPS_AT_A_TIME = 20
const TILE = 96
/** How many of the next groups the panel shows, one face of each. */
const NEXT = 8

/** One per card on screen (the same server group can be on two pages). */
const headingId = (card: Card) => `group-${card.key}`

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** The same set, with `id` added or removed. */
const toggled = (set: ReadonlySet<string>, id: string): ReadonlySet<string> => {
  const next = new Set(set)
  if (!next.delete(id)) next.add(id)
  return next
}

type Notice = { text: string; ignored?: string[]; failed?: boolean } // (ignored: can be put back)

function useFaces(show: ShownFaces) {
  const { endpoints } = useBackend()
  return useInfiniteQuery({
    queryKey: keys.facesShown(show),
    queryFn: ({ pageParam }) => endpoints.facesToName(pageParam, GROUPS_AT_A_TIME, show),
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
}

/**
 * Every unplaced face of the pictures and videos in the library, in groups of lookalikes. The ones
 * too small, turned or doubtful to recognise wait in a closed section, and so do the ones put aside
 * with Ignore.
 */
export function FacesToNamePage() {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const found = useFaces('clear')
  const first = found.data?.pages[0]
  const allGroups = useUi((ui) => ui.allGroups)
  const answering = useIsMutating({ mutationKey: [ANSWERING] }) > 0
  const left = first ? first.total_faces - first.unclear_faces : 0
  const [notice, setNotice] = useState<Notice | null>(null)
  const noticeRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    noticeRef.current?.focus() // the button that was pressed is gone with its card
  }, [notice])
  const reload = () => queryClient.invalidateQueries({ queryKey: keys.facesToName })
  const undo = useMutation({
    mutationFn: (ids: string[]) => endpoints.ignoreFaces(ids, false),
    onSuccess: () => setNotice({ text: 'Put back.' }),
    // (Undo stays offered: the faces are still ignored)
    onError: (error, ids) => setNotice({ text: errorMessage(error), ignored: ids, failed: true }),
    onSettled: reload,
  })

  return (
    <section className="flex flex-col gap-4">
      <Panel>
        <h1 className={left > 0 ? 'sr-only' : undefined}>Faces to name</h1>
        {left > 0 ? (
          <BigNumber value={left}>{left === 1 ? 'face to name' : 'faces to name'}</BigNumber>
        ) : null}
        <p className="text-sm text-pretty">
          Faces that look alike are grouped as a suggestion only: nothing is saved, and nobody is
          named, until you name them. A similarity score is not the probability that they are the
          same person, so check each group first.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="panel-outline"
            disabled={answering}
            onClick={() => useUi.setState({ allGroups: !allGroups })}
          >
            {allGroups ? 'One question at a time' : 'Show all groups'}
          </Button>
          <Button
            size="sm"
            variant="panel-outline"
            disabled={found.isFetching}
            onClick={() => void reload()}
          >
            Reload the faces
          </Button>
        </div>
      </Panel>
      {notice ? (
        <div
          ref={noticeRef}
          role={notice.failed ? 'alert' : 'status'}
          aria-label="Naming result"
          tabIndex={-1}
          className="sticky top-0 z-20 flex items-center gap-3 rounded-md border bg-background p-3 font-medium shadow-sm"
        >
          {notice.text}
          {notice.ignored ? (
            <Button
              size="sm"
              variant="outline"
              disabled={undo.isPending}
              onClick={() => undo.mutate(notice.ignored ?? [])}
            >
              Undo
            </Button>
          ) : null}
        </div>
      ) : null}
      {first && first.total_faces === 0 ? (
        <div className="rounded-lg border border-dashed p-10 text-center text-muted-foreground">
          <p className="font-medium text-foreground">No faces to name</p>
          <p>
            Faces the app is unsure about appear here once pictures and videos have been processed.
          </p>
        </div>
      ) : null}
      {first && first.total_faces > 0 && first.total_groups === 0 ? (
        <p>Only unclear faces are left.</p>
      ) : null}
      <FaceGroups show="clear" one={!allGroups} onNotice={setNotice} />
      {first && first.unclear_faces > 0 ? (
        <Closed title={`Unclear faces (${first.unclear_faces})`}>
          <p className="text-sm text-muted-foreground">
            Too small, too turned away or too blurred to recognise well. You can name them, ignore
            them or leave them here.
          </p>
          <FaceGroups show="unclear" onNotice={setNotice} />
        </Closed>
      ) : null}
      {first && first.ignored_faces > 0 ? (
        <Closed title={`Ignored faces (${first.ignored_faces})`}>
          <FaceGroups show="ignored" onNotice={setNotice} />
        </Closed>
      ) : null}
    </section>
  )
}

/** A section whose contents are read only once it is opened. */
function Closed({ title, children }: { title: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <section aria-label={title} className="flex flex-col gap-3 border-t pt-4">
      <h2>
        <Button variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? <ChevronDown aria-hidden /> : <ChevronRight aria-hidden />}
          {title}
        </Button>
      </h2>
      {open ? children : null}
    </section>
  )
}

/**
 * One list of groups. A group is only a suggestion drawn on this screen: nothing is saved, and
 * nobody is named, until a person names it. Every face of a group starts selected; "Not this
 * person" takes one out, and it stays on the screen by itself. Faces and groups can also be put
 * together by hand and named in one go.
 *
 * With `one`, a single group is on the screen, large, and the panel shows who comes next. A group
 * that is skipped goes to the back.
 */
function FaceGroups({
  show,
  one = false,
  onNotice,
}: {
  show: ShownFaces
  one?: boolean
  onNotice: (notice: Notice) => void
}) {
  const found = useFaces(show)
  const [apart, setApart] = useState<ReadonlySet<string>>(new Set()) // taken out of their group
  const [unticked, setUnticked] = useState<ReadonlySet<string>>(new Set()) // unticked by hand
  // A face is named only once its crop has been drawn. One whose picture failed is named only if
  // ticked on purpose.
  const [shown, setShown] = useState<ReadonlySet<string>>(new Set())
  const [failed, setFailed] = useState<ReadonlySet<string>>(new Set())
  const [forced, setForced] = useState<ReadonlySet<string>>(new Set())
  const [joined, setJoined] = useState<ReadonlySet<string>>(new Set()) // groups put together

  const [skipped, setSkipped] = useState<readonly string[]>([]) // in the order they were skipped
  const [asked, setAsked] = useState<string | null>(null) // the key of the question on the screen
  // An answer being saved tells how it went in its own card: nobody moves on before that.
  const answering = useIsMutating({ mutationKey: [ANSWERING] }) > 0

  const [focus, setFocus] = useState<string | null>(null)
  useEffect(() => {
    if (focus) document.getElementById(focus)?.focus()
  }, [focus, apart])

  const pages = found.data?.pages ?? []
  // Pages are read at different moments, so a face can come twice (or a group move): shown once.
  const seen = new Set<string>()
  const cardIds = new Set<string>()
  const drawn: Omit<Card, 'key'>[] = pages
    .flatMap((page) => page.groups)
    .flatMap((group) => {
      const fresh = group.faces.filter((face) => !seen.has(face.representation_id))
      fresh.forEach((face) => seen.add(face.representation_id))
      const inside = fresh.filter((face) => !apart.has(face.representation_id))
      // (two pages read at different moments can both hold a group of this id)
      const uniqueId = (id: string, face: string) => {
        const unique = cardIds.has(id) ? `${id}:${face}` : id
        cardIds.add(unique)
        return unique
      }
      return [
        ...(inside.length > 0
          ? [
              {
                id: uniqueId(group.id, inside[0].representation_id),
                suggested: group.suggested,
                faces: inside,
              },
            ]
          : []),
        ...fresh
          .filter((face) => apart.has(face.representation_id))
          .map((face) => ({
            id: `alone-${face.representation_id}`,
            suggested: null,
            faces: [face],
          })),
      ]
    })
  const keyOf = useCardKeys(drawn)
  const cards: Card[] = drawn.map((card) => ({ ...card, key: keyOf(card) }))
  const stateOf = (face: FaceToName): FaceState =>
    failed.has(face.representation_id)
      ? 'failed'
      : shown.has(face.representation_id)
        ? 'ready'
        : 'loading'
  const ticked = (face: FaceToName) =>
    stateOf(face) === 'ready'
      ? !unticked.has(face.representation_id)
      : stateOf(face) === 'failed' && forced.has(face.representation_id)
  const named = (card: Card) => card.faces.filter(ticked)
  const add = (set: ReadonlySet<string>, id: string) => (set.has(id) ? set : new Set(set).add(id))
  // (groups are put together only where several are on the screen)
  const together = one ? [] : cards.filter((card) => joined.has(card.key))
  const first = pages[0]
  const turns = [
    ...cards.filter((card) => !skipped.includes(card.key)),
    ...skipped.flatMap((key) => cards.filter((card) => card.key === key)),
  ]
  // A reload can put other groups first: the question stays while its group does (with other faces
  // in it, it is asked afresh).
  const now =
    turns.find((card) => card.key === asked) ??
    turns.find((card) => asked?.startsWith(`${card.id}#`)) ??
    turns[0]
  if (one && now && now.key !== asked) setAsked(now.key)
  const next = turns.filter((card) => card !== now)
  const ask = (card: Card) => {
    setAsked(card.key)
    setFocus(headingId(card)) // the button that was pressed goes away with the question
  }

  const { hasNextPage, isFetching, isError, fetchNextPage } = found
  const few = one && cards.filter((card) => !skipped.includes(card.key)).length <= NEXT
  useEffect(() => {
    // (not during a reload: asking for more would cancel it)
    if (few && hasNextPage && !isFetching && !isError) void fetchNextPage()
  }, [few, hasNextPage, isFetching, isError, fetchNextPage])

  return (
    <div className="flex flex-col gap-4">
      {found.isPending ? <p className="text-muted-foreground">Loading…</p> : null}
      {found.isError ? (
        <p role="alert" className="text-destructive">
          The faces to name could not be loaded: {errorMessage(found.error)}
        </p>
      ) : null}
      {first && first.total_faces > first.grouped_faces ? (
        <p role="status" className="text-sm text-muted-foreground">
          Showing groups for {first.grouped_faces} of {first.total_faces} faces.{' '}
          {show === 'ignored' ? 'Putting some back' : 'Naming some'} brings the rest into view.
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
            {plural(together.flatMap(named).length, 'face', 'faces')} will be named together
          </p>
          <NameFaces
            faceIds={together.flatMap(named).map((f) => f.representation_id)}
            onNamed={(text) => onNotice({ text })}
          />
        </div>
      ) : null}
      {one && next.length > 0 ? (
        <Panel>
          <div className="order-last mt-auto flex flex-col gap-2">
            <h2 className="text-base">After this one</h2>
            <ul className="grid grid-cols-4 gap-2">
              {next.slice(0, NEXT).map((card) => (
                <li key={card.key}>
                  <button
                    type="button"
                    aria-label={`Go to ${titleOf(card)}`}
                    disabled={answering}
                    className="block w-full rounded-lg outline-none hover:opacity-85 disabled:opacity-60 focus-visible:ring-3 focus-visible:ring-white"
                    onClick={() => ask(card)}
                  >
                    <ObservationFace face={card.faces[0]} size="fill" label="" />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </Panel>
      ) : null}
      <ul className="flex flex-col gap-3">
        {(one ? (now ? [now] : []) : cards).map((card) => (
          <li key={card.key}>
            <GroupCard
              card={card}
              large={one}
              answering={answering}
              onSkip={
                one && next.length > 0
                  ? () => {
                      setSkipped([...skipped.filter((key) => key !== card.key), card.key])
                      ask(next[0])
                    }
                  : undefined
              }
              ignored={show === 'ignored'}
              stateOf={stateOf}
              ticked={ticked}
              picked={!one && joined.has(card.key)}
              onPick={() => setJoined(toggled(joined, card.key))}
              onTick={(id) =>
                failed.has(id) ? setForced(toggled(forced, id)) : setUnticked(toggled(unticked, id))
              }
              onShown={(id) => setShown((now) => add(now, id))}
              onFail={(id) => setFailed((now) => add(now, id))}
              onNotice={onNotice}
              onTakeOut={(id) => {
                setApart(new Set(apart).add(id))
                setFocus(headingId(card)) // the button goes away: keep the keyboard in the card
              }}
              selected={named(card)}
            />
          </li>
        ))}
      </ul>
      {found.hasNextPage && (!one || found.isError) ? (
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
    </div>
  )
}

type FaceState = 'loading' | 'ready' | 'failed'

/**
 * What names a card and so what a person has done in it (a typed name, a pick). A card keeps its key
 * while it only loses faces (one taken out, or named elsewhere) and gets a new one when a face it
 * did not show appears in it, so a name is never given to faces that came in under it. Keys only
 * ever move forward, so a pick a reload dropped cannot come back.
 */
function useCardKeys(cards: Omit<Card, 'key'>[]): (card: Omit<Card, 'key'>) => string {
  const [known, setKnown] = useState<
    ReadonlyMap<string, { faces: ReadonlySet<string>; epoch: number }>
  >(new Map())
  let changed: Map<string, { faces: ReadonlySet<string>; epoch: number }> | null = null
  const edit = () => (changed ??= new Map(known))
  for (const card of cards) {
    const faces = new Set(card.faces.map((face) => face.representation_id))
    const before = (changed ?? known).get(card.id)
    if (!before) {
      edit().set(card.id, { faces, epoch: 0 })
    } else if ([...faces].some((id) => !before.faces.has(id))) {
      edit().set(card.id, { faces, epoch: before.epoch + 1 })
    } else if (faces.size !== before.faces.size) {
      edit().set(card.id, { faces, epoch: before.epoch }) // (a face that leaves and returns is new)
    }
  }
  if (changed) setKnown(changed)
  const current = changed ?? known
  return (card) => `${card.id}#${current.get(card.id)?.epoch ?? 0}`
}

const titleOf = (card: Pick<Card, 'faces'>) =>
  card.faces.length === 1 ? 'A face on its own' : `${card.faces.length} faces that look alike`

function GroupCard({
  card,
  large,
  answering,
  onSkip,
  ignored,
  stateOf,
  ticked,
  picked,
  selected,
  onPick,
  onTick,
  onShown,
  onFail,
  onNotice,
  onTakeOut,
}: {
  card: Card
  large: boolean // the only question on the screen
  answering: boolean
  onSkip?: () => void
  ignored: boolean
  stateOf: (face: FaceToName) => FaceState
  ticked: (face: FaceToName) => boolean
  picked: boolean
  selected: FaceToName[] // the faces that would be named
  onPick: () => void
  onTick: (id: string) => void
  onShown: (id: string) => void
  onFail: (id: string) => void
  onNotice: (notice: Notice) => void
  onTakeOut: (id: string) => void
}) {
  const alone = card.faces.length === 1
  const title = titleOf(card)
  const id = headingId(card)
  // The suggestion rests on the faces that clearly resemble the person: it is offered only while
  // at least half the faces still being named do (the rule the server used on the whole group).
  const carried = selected.filter((face) => face.clear).length
  const holds = card.suggested !== null && selected.length > 0 && 2 * carried >= selected.length
  const suggested = holds ? card.suggested : null
  const faceIds = selected.map((face) => face.representation_id)
  const loading = card.faces.filter((face) => stateOf(face) === 'loading').length
  const files = new Set(card.faces.map((face) => face.source_id)).size
  const ask = suggested
    ? `Is this ${personLabel(suggested.identity_id, suggested.person)}?`
    : 'Who is this?'
  return (
    <div
      role="group"
      aria-labelledby={id}
      className={`flex flex-col gap-4 ${large ? '' : 'rounded-xl border bg-card p-4'}`}
    >
      {large ? (
        <div className="flex flex-col gap-1">
          <h2 className="text-[2.125rem] leading-[1.1] tracking-[-0.015em]">{ask}</h2>
          <p className="text-muted-foreground">
            <span id={id} tabIndex={-1} className="outline-none">
              {title}
            </span>
            {alone ? '' : `, from ${plural(files, 'photo or video', 'photos and videos')}`}
          </p>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <h2 id={id} tabIndex={-1} className="outline-none">
            {title}
          </h2>
          {suggested ? (
            <span className="text-sm text-muted-foreground">
              {`Suggested: ${personLabel(suggested.identity_id, suggested.person)}`}
            </span>
          ) : null}
          {ignored ? null : (
            <label className="ml-auto flex items-center gap-2 text-sm">
              <input type="checkbox" checked={picked} onChange={onPick} />
              Pick to name with other groups
            </label>
          )}
        </div>
      )}
      <ul className={large ? `grid gap-3 ${columnsFor(card.faces.length)}` : 'flex flex-wrap gap-3'}>
        {card.faces.map((face, index) => (
          <li key={face.representation_id}>
            <Tile
              face={face}
              large={large}
              position={index + 1}
              state={stateOf(face)}
              ticked={ticked(face)}
              canTakeOut={!alone}
              scored={suggested !== null}
              onTick={() => onTick(face.representation_id)}
              onShown={() => onShown(face.representation_id)}
              onFail={() => onFail(face.representation_id)}
              onTakeOut={() => onTakeOut(face.representation_id)}
            />
          </li>
        ))}
      </ul>
      {/* (of a large group the answer stays in view while its faces are looked through) */}
      <div
        className={`flex flex-col gap-4 ${large ? 'border-t bg-background pt-4 pb-5 tall:sticky tall:bottom-0' : ''}`}
      >
        {loading > 0 ? (
          <p className="text-sm text-muted-foreground">
            {large
              ? `${plural(loading, 'face is', 'faces are')} not included yet: scroll to see ${loading === 1 ? 'it' : 'them'} first.`
              : `${plural(loading, 'face is', 'faces are')} still loading and not included yet.`}
          </p>
        ) : null}
        {picked ? (
          <p className="text-sm text-muted-foreground">
            Picked: it is named with the other picked groups, above.
          </p>
        ) : ignored ? null : (
          <NameFaces
            faceIds={faceIds}
            large={large}
            suggested={holds ? card.suggested : null}
            onNamed={(text) => onNotice({ text })}
          />
        )}
        {picked ? null : (
          <div className="flex flex-wrap items-start justify-between gap-2">
            <IgnoreFaces faceIds={faceIds} ignored={ignored} onDone={onNotice} />
            {onSkip ? (
              <Button size="sm" variant="ghost" disabled={answering} onClick={onSkip}>
                Skip for now
              </Button>
            ) : null}
          </div>
        )}
      </div>
    </div>
  )
}

/** The faces of the one question on the screen: as large as lets up to 12 be seen at once. */
const columnsFor = (faces: number) =>
  faces <= 3
    ? 'grid-cols-[repeat(auto-fill,minmax(13rem,1fr))]'
    : faces <= 8
      ? 'grid-cols-[repeat(auto-fill,minmax(11rem,1fr))]'
      : 'grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))]'

/** Puts the faces aside, or back. They stay in the library either way. */
function IgnoreFaces({
  faceIds,
  ignored,
  onDone,
}: {
  faceIds: string[]
  ignored: boolean
  onDone: (notice: Notice) => void
}) {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const change = useMutation({
    mutationKey: [ANSWERING],
    // (the most one request takes: of a bigger group the rest stay on the card)
    mutationFn: (ids: string[]) => endpoints.ignoreFaces(ids, !ignored),
    onSuccess: (_done, ids) => {
      onDone(ignored ? { text: 'Put back.' } : { text: `Ignored ${plural(ids.length, 'face', 'faces')}.`, ignored: ids })
      return queryClient.invalidateQueries({ queryKey: keys.facesToName })
    },
  })
  return (
    <div className="flex flex-col items-start gap-1">
      <Button
        size="sm"
        variant="outline"
        disabled={change.isPending || faceIds.length === 0}
        onClick={() => change.mutate(faceIds.slice(0, NAME_AT_ONCE))}
      >
        {ignored ? 'Put back' : 'Ignore'}{' '}
        {plural(Math.min(faceIds.length, NAME_AT_ONCE), 'face', 'faces')}
      </Button>
      {change.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {errorMessage(change.error)}
        </p>
      ) : null}
    </div>
  )
}

function Tile({
  face,
  large,
  position,
  state,
  ticked,
  canTakeOut,
  scored,
  onTick,
  onShown,
  onFail,
  onTakeOut,
}: {
  face: FaceToName
  large: boolean
  position: number
  state: FaceState
  ticked: boolean
  canTakeOut: boolean
  scored: boolean // the score is to the person suggested for this card, if it has one
  onTick: () => void
  onShown: () => void
  onFail: () => void
  onTakeOut: () => void
}) {
  return (
    <div
      className={
        large
          ? 'flex flex-wrap items-center gap-x-3 gap-y-1 *:first:basis-full [&_:is(a,button,input)]:scroll-mb-56'
          : 'flex w-28 flex-col items-start gap-1'
      }
    >
      <OnScreen size={large ? 'fill' : TILE}>
        {/* Only a face whose picture has been drawn is named. */}
        <ObservationFace
          face={face}
          size={large ? 'fill' : TILE}
          label="A face to name"
          onShown={onShown}
          onFail={onFail}
        />
      </OnScreen>
      {state === 'failed' ? (
        <span role="alert" className="text-xs text-destructive">
          Its picture could not be loaded, so it is not ticked. Tick it to name it anyway.
        </span>
      ) : null}
      {state === 'loading' ? <span className="text-xs text-muted-foreground">Loading…</span> : null}
      <label className="flex items-center gap-1 text-sm">
        <input type="checkbox" checked={ticked} disabled={state === 'loading'} onChange={onTick} />
        Face {position}
      </label>
      {scored && face.similarity !== null ? (
        <span className="text-xs text-muted-foreground">
          similarity score {face.similarity.toFixed(2)}
        </span>
      ) : null}
      <Link
        to={`/library/source/${face.source_id}`}
        aria-label={`Open where face ${position} was found`}
        className="text-sm underline"
      >
        Open
      </Link>
      {canTakeOut ? (
        <Button size="xs" variant="outline" onClick={onTakeOut}>
          Not this person
        </Button>
      ) : null}
    </div>
  )
}

/** Loads its picture only once it is near the screen: a face crop loads its whole original,
 * and a video face is cut from its frame when asked for. A large one (`fill`) loads once it is on
 * the screen, above the answer: the answer is always in view there, and must not take in a face
 * nobody has scrolled to. */
function OnScreen({ size, children }: { size: number | 'fill'; children: ReactNode }) {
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
      { rootMargin: size === 'fill' ? '0px 0px -160px 0px' : '300px' },
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [near, size])
  return (
    <div
      ref={box}
      className={size === 'fill' ? 'aspect-square w-full' : undefined}
      style={size === 'fill' ? undefined : { width: size, height: size }}
    >
      {near ? children : null}
    </div>
  )
}
