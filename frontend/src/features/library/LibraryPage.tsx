import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { keys } from '@/api/keys'
import { BigNumber, Panel } from '@/app/Panel'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { chooseFolder, chooseImages, type FolderChoice } from '@/native/backend'
import { useUi, whileWorking } from '@/state/ui'
import { FfmpegRetry } from '../FfmpegRetry'
import { OneDriveWarning } from '../OneDriveWarning'
import { FolderQuestion } from './FolderQuestion'
import { PeopleRow } from './PeopleRow'
import { SourceCard } from './SourceCard'
import { importBatch } from './importBatch'
import { batchSummary, errorMessage, importSummary, type ImportOutcome } from './messages'

export function LibraryPage() {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  // A screen that sent us here (a deleted image's page) may have something to tell.
  const arrived = (useLocation().state as { notice?: string | null } | null)?.notice ?? null
  // An import that ended while another screen was open is told about when this one opens.
  const ended = useUi.getState().importResult
  const [notice, setNotice] = useState<string | null>(
    [arrived, ended === null ? null : importSummary(ended)].filter(Boolean).join(' ') || null,
  )
  const [ffmpegUnavailable, setFfmpegUnavailable] = useState(ended?.mediaToolsMissing === true)
  const [view, setView] = useState<'library' | 'bin'>('library')
  const bin = view === 'bin'

  const sources = useInfiniteQuery({
    queryKey: bin ? keys.recycledSources : keys.sources,
    queryFn: ({ pageParam }) => endpoints.listSources(pageParam, bin ? 'RECYCLED' : 'ACTIVE'),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.page.next_cursor ?? undefined,
  })

  const importRun = useUi((ui) => ui.importRun)
  // Stop and Process all come and go by themselves; a keyboard user who is on one when it goes
  // would be left on nothing, so focus moves to the page heading.
  const heading = useRef<HTMLHeadingElement>(null)
  const keepFocus = useCallback((button: HTMLButtonElement | null) => {
    if (button === null) return
    return () => {
      if (document.activeElement === button) heading.current?.focus()
    }
  }, []) // (the same function every time: it must run when the button goes, not at every draw)

  const importImages = useMutation({
    mutationFn: async () => {
      const paths = await chooseImages()
      if (paths.length > 0) await importBatch(paths, { endpoints, queryClient }) // (none: cancelled)
    },
    onError: (error) => setNotice(errorMessage(error)),
  })
  const [picked, setPicked] = useState<FolderChoice | null>(null)
  const pickFolder = useMutation({
    mutationFn: chooseFolder,
    onSuccess: setPicked,
    onError: () => setNotice('The folder could not be read.'),
  })
  const importFolder = useMutation({
    mutationFn: (files: string[]) => importBatch(files, { endpoints, queryClient }, true),
    onError: (error) => setNotice(errorMessage(error)),
  })
  useEffect(() => {
    const show = (result: ImportOutcome) => {
      useUi.setState({ importResult: null })
      setNotice(importSummary(result))
      if (result.mediaToolsMissing) setFfmpegUnavailable(true)
    }
    // (the one read at the first render is shown already: take it out of the store)
    if (ended !== null && useUi.getState().importResult === ended) {
      useUi.setState({ importResult: null })
    }
    const unsubscribe = useUi.subscribe((ui, before) => {
      if (ui.importResult !== null && ui.importResult !== before.importResult) {
        show(ui.importResult)
      }
    })
    const late = useUi.getState().importResult // an import that ended since that render
    if (late !== null && late !== ended) queueMicrotask(() => show(late))
    return unsubscribe
  }, [ended])

  const batch = useQuery({
    queryKey: keys.batch,
    queryFn: async () => {
      const before = useUi.getState()
      const counts = await endpoints.batchCounts(before.idleSince)
      const after = useUi.getState()
      // The queue is empty, and no import or Process all was under way at any moment of the
      // reading: a batch that starts now is counted from this moment.
      // (a reading that arrives late, after a newer one, must not move it back)
      const newest =
        after.idleSince === null || Date.parse(counts.as_of) > Date.parse(after.idleSince)
      if (
        newest &&
        counts.active === 0 &&
        before.working === 0 &&
        after.working === 0 &&
        before.workSeq === after.workSeq
      ) {
        useUi.setState({ idleSince: counts.as_of })
      }
      return counts
    },
    enabled: !bin,
  })
  const counts = batch.data
  const leftovers = counts ? counts.failed + counts.waiting : 0
  const importing = importImages.isPending || importFolder.isPending || importRun !== null
  const summary = !bin && counts ? batchSummary(counts, importRun !== null) : null
  const refreshBatch = () => queryClient.invalidateQueries({ queryKey: keys.sources })

  const startAll = useMutation({
    mutationFn: () => whileWorking(() => endpoints.startBatch()),
    onSuccess: () => setNotice(null),
    onError: (error) => setNotice(errorMessage(error)),
    onSettled: refreshBatch,
  })
  const stop = useMutation({
    mutationFn: () => endpoints.stopBatch(),
    onSuccess: () => {
      if (useUi.getState().importRun === null) {
        setNotice('Stopped. Pictures already finished are kept.')
      }
    },
    onError: (error) => setNotice(errorMessage(error)),
    onSettled: refreshBatch,
  })

  const total = !bin && counts ? counts.pictures + counts.videos : 0
  const videos = counts?.videos === 1 ? 'video' : 'videos'
  // How far the work under way is, where its size is known.
  const batchNow = counts && counts.active > 0 ? counts.batch : null
  const under = importRun ?? (batchNow && { ...batchNow, done: batchNow.done + batchNow.failed })
  const far = under && under.total > 0 ? Math.min(1, under.done / under.total) : null
  const items = sources.data?.pages.flatMap((page) => page.items) ?? []

  return (
    <section className="flex flex-col gap-4">
      <Panel>
        <h1 ref={heading} tabIndex={-1} className={`outline-none ${total > 0 ? 'sr-only' : ''}`}>
          {bin ? 'Recycle bin' : 'Library'}
        </h1>
        {total > 0 && counts ? (
          <BigNumber value={counts.pictures || counts.videos}>
            {counts.pictures > 0 ? (counts.pictures === 1 ? 'photo' : 'photos') : videos}
            {counts.pictures > 0 && counts.videos > 0
              ? `, ${counts.videos.toLocaleString('en')} ${videos}`
              : ''}
          </BigNumber>
        ) : null}
        <div role="group" aria-label="Library view" className="flex gap-2">
          {(['library', 'bin'] as const).map((which) => (
            <Button
              key={which}
              size="sm"
              variant="panel-outline"
              className={view === which ? 'bg-white/20' : 'border-transparent'}
              aria-pressed={view === which}
              onClick={() => setView(which)}
            >
              {which === 'bin' ? 'Recycle bin' : 'Library'}
            </Button>
          ))}
        </div>
        {bin ? null : (
          <div className="mt-auto flex flex-col gap-2">
            {summary ? (
              <p aria-label="Batch progress" role="status">
                {summary}
              </p>
            ) : null}
            {far !== null ? (
              <div aria-hidden className="mb-3 h-1.5 overflow-hidden rounded-sm bg-white/25">
                <div className="h-full bg-white" style={{ width: `${far * 100}%` }} />
              </div>
            ) : null}
            <Button
              variant={picked === null ? 'panel' : 'panel-outline'} // (one main button at a time)
              disabled={importing || pickFolder.isPending || picked !== null}
              onClick={() => importImages.mutate()}
            >
              {importRun
                ? `Importing ${importRun.done} of ${importRun.total}…`
                : importing
                  ? 'Importing…'
                  : 'Import photos and videos'}
            </Button>
            <Button
              variant="panel-outline"
              disabled={importing || pickFolder.isPending || picked !== null}
              onClick={() => pickFolder.mutate()}
            >
              {pickFolder.isPending ? 'Looking in the folder…' : 'Import a folder'}
            </Button>
            {importRun !== null || (counts?.active ?? 0) > 0 ? (
              <Button
                ref={keepFocus}
                variant="panel-outline"
                // (not `disabled`: a browser takes focus off a button that becomes disabled)
                aria-disabled={stop.isPending}
                className={stop.isPending ? 'opacity-50' : undefined}
                onClick={() => {
                  if (stop.isPending) return
                  useUi.setState((ui) => ({
                    importRun: ui.importRun && { ...ui.importRun, stopping: true },
                  }))
                  stop.mutate()
                }}
              >
                Stop
              </Button>
            ) : null}
            {leftovers > 0 && !importing ? (
              <Button
                ref={keepFocus}
                variant="panel-outline"
                aria-disabled={startAll.isPending}
                className={startAll.isPending ? 'opacity-50' : undefined}
                onClick={() => {
                  if (!startAll.isPending) startAll.mutate()
                }}
              >
                Process all ({leftovers})
              </Button>
            ) : null}
          </div>
        )}
      </Panel>

      {picked !== null && !bin ? (
        <FolderQuestion
          choice={picked}
          onImport={() => {
            setPicked(null)
            heading.current?.focus()
            importFolder.mutate(picked.files)
          }}
          onCancel={() => {
            setPicked(null)
            heading.current?.focus()
          }}
        />
      ) : null}
      <OneDriveWarning>
        <Link className="underline" to="/setup">
          Choose another folder in Setup
        </Link>
      </OneDriveWarning>
      {notice ? (
        <p
          role="status"
          aria-label="Library notice"
          className="rounded-md bg-muted px-3 py-2 text-sm"
        >
          {notice}
        </p>
      ) : null}
      {ffmpegUnavailable ? (
        <FfmpegRetry
          onReady={() => {
            setFfmpegUnavailable(false)
            setNotice('Video and camera support is ready. Try importing again.')
          }}
        />
      ) : null}

      {sources.isPending ? <p className="text-muted-foreground">Loading your library…</p> : null}
      {sources.isError ? (
        <p role="alert" className="text-destructive">
          Your library could not be loaded: {errorMessage(sources.error)}
        </p>
      ) : null}
      {sources.isSuccess && items.length === 0 ? (
        <div className="rounded-lg border border-dashed p-10 text-center text-muted-foreground">
          {bin ? (
            <>
              <p className="font-medium text-foreground">The recycle bin is empty</p>
              <p>Photos and videos you recycle wait here until you restore them.</p>
            </>
          ) : (
            <>
              <p className="font-medium text-foreground">Nothing here yet</p>
              <p>Import photos and videos to find and group the people in them.</p>
              <p>Photos start by themselves. A video waits for you to press Process.</p>
            </>
          )}
        </div>
      ) : null}

      {items.length > 0 && !bin ? <PeopleRow /> : null}
      {items.length > 0 ? (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(14.5rem,1fr))] gap-x-3 gap-y-6">
          {items.map((source) => (
            <SourceCard key={source.id} source={source} recycled={bin} onNotice={setNotice} />
          ))}
        </ul>
      ) : null}

      {sources.hasNextPage ? (
        <Button
          variant="outline"
          className="self-center"
          disabled={sources.isFetchingNextPage}
          onClick={() => void sources.fetchNextPage()}
        >
          {sources.isFetchingNextPage ? 'Loading…' : 'Load more'}
        </Button>
      ) : null}
    </section>
  )
}
