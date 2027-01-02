import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { Link } from 'react-router'
import { keys } from '@/api/keys'
import type { FaceAnswer, SearchCrop } from '@/api/types'
import { useBackend } from '@/app/useBackend'
import { choosePicture, inShell } from '@/native/backend'
import { Button } from '@/components/ui/button'
import { CroppedImage } from '../FaceCrop'
import { personLabel } from '../identities/label'
import { errorMessage } from '../library/messages'
import { useObjectUrl } from '../useSourceImage'

const SUPPORTED = ['image/jpeg', 'image/png', 'image/bmp', 'image/webp', 'image/avif', 'image/heic', 'image/heif']
// Windows often gives a HEIC no type at all (it has no HEIF codec registered), so its name decides.
const isSupported = (file: File) => SUPPORTED.includes(file.type) || /\.(heic|heif)$/i.test(file.name)
// Unique across visits to the screen: an answer still on its way for an earlier picture can never be
// taken for the answer to a later one that happens to reuse a number.
let pictures = 0
const nextPictureId = () => (pictures += 1)
const NOT_SUPPORTED = 'Only JPEG, PNG, BMP, WebP, AVIF and HEIC pictures can be searched with.'

/**
 * Search the library with a picture: who might the faces in it be? The picture can be chosen, dropped
 * onto the box, or pasted. It is sent once, nothing is saved (the app remembers neither the picture
 * nor the answer), and every face found gets its own list of possible people. The similarity is a
 * cosine similarity, not a probability: a high one is a reason to look, not proof.
 */
export function FaceSearch() {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  // The picture lives here, not in the query cache: leaving the screen drops it.
  // (a picture chosen in the native dialog is only a path: the backend reads it, once)
  const [picture, setPicture] = useState<{ id: number; file?: File; path?: string } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const chooser = useRef<HTMLInputElement>(null)
  const url = useObjectUrl(picture?.file)
  // While the person looks for a picture, the recognition model gets ready. If it cannot, the search
  // says so.
  useEffect(() => void endpoints.warmFaceSearch().catch(() => {}), [endpoints])
  // An event that changes a face, a name or an image refreshes this like any search: the old answer
  // is hidden while it is asked again, so a forgotten or deleted person is never left on screen.
  // Counts the invalidations of the search, so an answer asked before one is never kept after it.
  const invalidations = useRef(0)
  useEffect(
    () =>
      queryClient.getQueryCache().subscribe((event) => {
        if (
          event.type === 'updated' &&
          event.action.type === 'invalidate' &&
          event.query.queryKey[0] === 'search'
        ) {
          invalidations.current += 1
        }
      }),
    [queryClient],
  )
  const ask = () =>
    picture?.file ? endpoints.searchFace(picture.file) : endpoints.searchFaceByPath(picture?.path ?? '')
  const search = useQuery({
    queryKey: keys.faceSearch(picture?.id ?? 0),
    queryFn: async () => {
      for (;;) {
        const before = invalidations.current
        const answer = await ask()
        // A forget, delete or merge that happened while this was on its way makes it stale: ask again.
        if (before === invalidations.current) return answer
      }
    },
    enabled: picture !== null,
    gcTime: 0,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const answer = search.isFetching || search.isError ? undefined : search.data

  const choose = async () => {
    if (!inShell()) {
      chooser.current?.click()
      return
    }
    try {
      const path = await choosePicture()
      if (path === null) return // the dialog was cancelled
      setProblem(null)
      setPicture({ id: nextPictureId(), path })
    } catch (error) {
      setProblem(`The file dialog could not be opened: ${errorMessage(error)}`)
    }
  }

  const take = (file: File | undefined) => {
    if (!file) return
    if (!isSupported(file)) {
      setProblem(NOT_SUPPORTED)
      return
    }
    setProblem(null)
    setPicture({ id: nextPictureId(), file })
  }

  useEffect(() => {
    // A picture copied from anywhere (a screenshot, a web page) can be pasted straight in.
    const paste = (event: ClipboardEvent) => {
      const file = [...(event.clipboardData?.files ?? [])].find((f) => f.type.startsWith('image/'))
      if (file) {
        event.preventDefault()
        take(file)
      }
    }
    window.addEventListener('paste', paste)
    return () => window.removeEventListener('paste', paste)
  })

  const drop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    take(event.dataTransfer.files[0])
  }

  return (
    <section aria-label="Search by face" className="flex flex-col gap-3">
      <h2 className="font-medium">Search with a picture</h2>
      <div
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
        className={`flex flex-wrap items-center gap-3 rounded-lg border border-dashed p-4 ${
          dragging ? 'bg-accent/40' : ''
        }`}
      >
        <input
          ref={chooser}
          type="file"
          accept={[...SUPPORTED, '.heic', '.heif'].join(',')}
          aria-label="Choose a picture"
          className="sr-only"
          onChange={(event) => {
            take(event.target.files?.[0])
            event.target.value = '' // (the same picture can be chosen again)
          }}
        />
        <Button type="button" variant="outline" onClick={() => void choose()}>
          Choose a picture
        </Button>
        <p className="min-w-0 text-sm text-muted-foreground">
          or drop one here, or paste one. It is only used for this search and is not saved.
        </p>
      </div>
      {problem ? (
        <p role="alert" className="text-destructive">
          {problem}
        </p>
      ) : null}
      <p role="status" aria-live="polite" aria-label="Face search status" className="text-muted-foreground">
        {search.isFetching
          ? 'Looking for faces…'
          : answer
            ? answer.faces.length === 0
              ? 'No face was found in this picture.'
              : `${answer.faces.length} ${answer.faces.length === 1 ? 'face' : 'faces'} found in this picture.`
            : ''}
      </p>
      {search.isError ? (
        <p role="alert" className="text-destructive">
          The picture could not be searched: {errorMessage(search.error)}
        </p>
      ) : null}
      {answer ? <Button type="button" variant="outline" onClick={() => setPicture(null)}>Clear results</Button> : null}
      {answer?.faces.map((face) => (
        <Face key={face.index} face={face} url={url} crop={answer.crops?.find((crop) => crop.index === face.index)} />
      ))}
    </section>
  )
}

const percent = (similarity: number) => similarity.toFixed(2)

/** One face of a searched picture and who it may be (also used by the search with a camera). */
export function Face({ face, url, crop }: { face: FaceAnswer; url: string | undefined; crop?: SearchCrop }) {
  const answer = face.identity_answer
  return (
    <section
      aria-label={`Face ${face.index + 1} of the picture`}
      className="flex flex-wrap gap-3 rounded-lg border p-3"
    >
      {crop ? (
        <SearchCropTile crop={crop} label={`Face ${face.index + 1}`} />
      ) : url ? (
        <CroppedImage url={url} box={face.bounding_box} label={`Face ${face.index + 1}`} />
      ) : null}
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        {answer ? (
          <p className="font-medium">
            Recognised as{' '}
            <Link to={`/identities/${answer.id}`}>{personLabel(answer.id, answer.person)}</Link>
          </p>
        ) : null}
        {face.status === 'UNKNOWN' ? (
          <p>No one in your library resembles this face.</p>
        ) : null}
        {face.status === 'POSSIBLE_PEOPLE' ? (
          <>
            <p className="font-medium">Possible people</p>
            <p className="text-sm text-muted-foreground">
              The closest people in your library, nearest first. The similarity is a score of how
              alike the faces look, not a probability that it is the same person.
            </p>
          </>
        ) : null}
        {!face.retrieval_complete ? (
          <p role="status" className="text-sm text-muted-foreground">
            The memory was still catching up, so closer matches may be missing. Try again shortly.
          </p>
        ) : null}
        <ul className="flex flex-col gap-1">
          {face.possible_people.map((p) => (
            <li key={p.identity.id} className="rounded-md border px-3 py-2">
              <Link to={`/identities/${p.identity.id}`}>
                <span className="font-medium">{personLabel(p.identity.id, p.identity.person)}</span>{' '}
                <span className="text-sm text-muted-foreground">
                  similarity {percent(p.similarity)} · {p.matching_faces} matching{' '}
                  {p.matching_faces === 1 ? 'face' : 'faces'} · {p.identity.source_count}{' '}
                  {p.identity.source_count === 1 ? 'image' : 'images'}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

function SearchCropTile({ crop, label }: { crop: SearchCrop; label: string }) {
  const blob = useMemo(() => {
    if (crop.status !== 'available' || !crop.data_base64 || !crop.placement) return undefined
    try {
      const binary = atob(crop.data_base64)
      return new Blob([Uint8Array.from(binary, (character) => character.charCodeAt(0))], { type: 'image/jpeg' })
    } catch {
      return undefined
    }
  }, [crop])
  const [preview, setPreview] = useState<{ blob: Blob; url: string }>()
  useEffect(() => {
    if (!blob) {
      // Synchronize the component with the browser's object URL registry.
      // oxlint-disable-next-line react/set-state-in-effect
      setPreview(undefined)
      return
    }
    const url = URL.createObjectURL(blob)
    // oxlint-disable-next-line react/set-state-in-effect
    setPreview({ blob, url })
    return () => URL.revokeObjectURL(url)
  }, [blob])
  const url = preview && preview.blob === blob ? preview.url : undefined
  const box = crop.placement
  return (
    <div className="relative size-24 shrink-0 overflow-hidden rounded-md bg-muted">
      {url && box ? <img src={url} alt={label} className="absolute max-w-none" style={{ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.width * 100}%`, height: `${box.height * 100}%` }} /> : <span className="text-xs">Face preview unavailable</span>}
    </div>
  )
}
