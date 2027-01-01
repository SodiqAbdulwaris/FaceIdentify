import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { ApiError } from '@/api/client'
import { keys } from '@/api/keys'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { CopyOut } from '../CopyOut'
import { StatusBadge } from '../StatusBadge'
import {
  ACTIVE_REFETCH_MS,
  canCancel,
  canPause,
  canProcess,
  canResume,
  canRetry,
  isActive,
} from '../status'
import { useSourceImage } from '../useSourceImage'
import { errorMessage } from '../library/messages'
import { useRunActions } from '../processing/useRunActions'
import { FaceCorrection } from './FaceCorrection'
import { FaceOverlay } from './FaceOverlay'
import { MissingOriginal } from './MissingOriginal'
import { missingReason } from './missing'
import { RecycleControl } from './RecycleControl'
import { ReprocessReviews } from './ReprocessReviews'
import { UnresolvedFaces } from './UnresolvedFaces'
import { clock } from '@/lib/utils'
import { labelFaces } from './faces'
import { VideoProgress, VideoTimeline } from './VideoPanel'

const kilobytes = (bytes: number | null) => (bytes === null ? '' : `${Math.ceil(bytes / 1024)} KB`)

export function SourcePage() {
  const { sourceId = '' } = useParams()
  const { endpoints } = useBackend()
  const [notice, setNotice] = useState<string | null>(null)
  const actions = useRunActions(setNotice)

  const source = useQuery({
    queryKey: keys.source(sourceId),
    queryFn: () => endpoints.getSource(sourceId),
    retry: false,
  })
  const missing = source.data?.availability !== 'AVAILABLE'
  // A video is not downloaded to be shown (it can be gigabytes): its page shows who appears when.
  const video = source.data?.type === 'VIDEO'
  const image = useSourceImage(sourceId, source.isSuccess && !missing && !video)
  const occurrences = useQuery({
    queryKey: keys.sourceOccurrences(sourceId),
    queryFn: () => endpoints.sourceOccurrences(sourceId),
    enabled: source.isSuccess,
  })
  const runs = useQuery({
    queryKey: keys.sourceRuns(sourceId),
    queryFn: () => endpoints.sourceRuns(sourceId),
    enabled: source.isSuccess,
    refetchInterval: (query) =>
      query.state.data?.items[0] && isActive(query.state.data.items[0].state)
        ? ACTIVE_REFETCH_MS
        : false,
  })

  const unplaced = useQuery({
    queryKey: keys.sourceUnresolved(sourceId),
    queryFn: () => endpoints.unresolvedFaces(sourceId),
    enabled: source.isSuccess,
  })

  if (source.isError) {
    const notFound = source.error instanceof ApiError && source.error.code === 'SOURCE_NOT_FOUND'
    return (
      <section className="flex flex-col gap-2">
        <h1 className="text-xl font-semibold">
          {notFound ? 'This image is not in your library' : 'This image could not be loaded'}
        </h1>
        {notFound ? null : <p role="alert">{errorMessage(source.error)}</p>}
        <Link to="/library" className="text-primary underline">
          Back to the library
        </Link>
      </section>
    )
  }
  if (source.isPending) return <p className="text-muted-foreground">Loading…</p>

  const detail = source.data
  const faces = labelFaces(occurrences.data?.items ?? [])
  const latest = runs.data?.items[0]
  const people = [...new Map(faces.map((f) => [f.occurrence.identity_id, f.label])).entries()]
  const what = video ? 'video' : 'image'

  return (
    <section className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <Link to="/library" className="text-sm text-muted-foreground hover:underline">
          ← Library
        </Link>
        <h1 className="text-xl font-semibold">{detail.display_name}</h1>
        <StatusBadge state={detail.processing_status} />
      </div>

      {notice ? (
        <p
          role="status"
          aria-label="Source notice"
          className="rounded-md bg-muted px-3 py-2 text-sm"
        >
          {notice}
        </p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(16rem,1fr)]">
        <div className="flex flex-col gap-4">
          {video ? (
            <>
              <p className="rounded-lg border p-4 text-sm text-muted-foreground">
                Video{detail.duration_ms !== null ? `, ${clock(detail.duration_ms)} long` : ''}
                {detail.width && detail.height ? `, ${detail.width} × ${detail.height}` : ''}
              </p>
              {latest && isActive(latest.state) ? (
                <VideoProgress run={latest} now={runs.dataUpdatedAt} />
              ) : null}
              <VideoTimeline durationMs={detail.duration_ms ?? 0} faces={faces} />
            </>
          ) : image.url ? (
            <FaceOverlay url={image.url} alt={detail.display_name} faces={faces} />
          ) : (
            <p className="rounded-lg border border-dashed p-10 text-center text-muted-foreground">
              {missing
                ? missingReason(detail.availability_reason)
                : image.isError
                  ? 'The image could not be loaded.'
                  : 'Loading the image…'}
            </p>
          )}
        </div>

        <div className="flex flex-col gap-5">
          <div className="flex flex-wrap gap-2">
            {canProcess(detail.processing_status) &&
            detail.current_processing_run_id === null &&
            !missing &&
            detail.state === 'ACTIVE' ? (
              <Button disabled={actions.busy} onClick={() => actions.process.mutate(sourceId)}>
                Process
              </Button>
            ) : null}
            {detail.current_processing_run_id !== null &&
            !isActive(detail.processing_status) &&
            !missing &&
            detail.state === 'ACTIVE' ? (
              <Button
                variant="outline"
                disabled={actions.busy}
                onClick={() => actions.reprocess.mutate(sourceId)}
              >
                Reprocess
              </Button>
            ) : null}
            {latest && canCancel(latest.state) ? (
              <Button
                variant="outline"
                disabled={actions.busy}
                onClick={() => actions.cancel.mutate(latest)}
              >
                Cancel processing
              </Button>
            ) : null}
            {video && latest && canPause(latest.state) ? (
              <Button
                variant="outline"
                disabled={actions.busy}
                onClick={() => actions.pause.mutate(latest)}
              >
                Pause
              </Button>
            ) : null}
            {video && latest && canResume(latest.state) ? (
              <Button disabled={actions.busy} onClick={() => actions.resume.mutate(latest)}>
                Resume
              </Button>
            ) : null}
            {latest && canRetry(latest.state) && !missing && detail.state === 'ACTIVE' ? (
              <Button disabled={actions.busy} onClick={() => actions.retry.mutate(latest)}>
                Try again
              </Button>
            ) : null}
          </div>

          {missing ? <MissingOriginal source={detail} onNotice={setNotice} /> : null}

          {missing ? null : (
            <CopyOut
              label="Copy to a folder"
              find={async () => ({ items: [{ id: detail.id, name: detail.display_name }], videos: 0 })}
            />
          )}

          <RecycleControl source={detail} onNotice={setNotice} />

          {latest && isActive(latest.state) ? (
            <p className="text-sm text-muted-foreground">
              Processing is under way. This page updates by itself.
            </p>
          ) : null}

          <div>
            <h2 className="mb-1 font-medium">People in this {what}</h2>
            {occurrences.isPending || unplaced.isPending ? (
              <p className="text-sm text-muted-foreground">Loading…</p>
            ) : people.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {unplaced.isError || (unplaced.data?.items.length ?? 0) > 0
                  ? 'Nobody has been named here yet.'
                  : detail.processing_status === 'COMPLETED'
                    ? `No faces were found in this ${what}.`
                    : `Nobody yet. Faces appear here once the ${what} has been processed.`}
              </p>
            ) : (
              <ul className="flex flex-col gap-1">
                {people.map(([identityId, label]) => (
                  <li key={identityId}>
                    <Link to={`/identities/${identityId}`} className="text-primary underline">
                      {label}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <UnresolvedFaces sourceId={sourceId} />

          <ReprocessReviews sourceId={sourceId} />

          {faces.length > 0 && !video ? (
            <div>
              <h2 className="mb-1 font-medium">Faces</h2>
              <ul className="flex flex-col gap-2">
                {faces.map((face) => (
                  <li key={face.occurrence.id} className="flex flex-col gap-1">
                    <span className="text-sm">{face.label}</span>
                    <FaceCorrection face={face} />
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div>
            <h2 className="mb-1 font-medium">Processing history</h2>
            {runs.isPending ? (
              <p className="text-sm text-muted-foreground">Loading…</p>
            ) : runs.isError ? (
              <p role="alert" className="text-sm text-destructive">
                The processing history could not be loaded: {errorMessage(runs.error)}
              </p>
            ) : runs.data.items.length === 0 ? (
              <p className="text-sm text-muted-foreground">This {what} has not been processed.</p>
            ) : (
              <ul className="flex flex-col gap-1">
                {runs.data.items.map((run) => (
                  <li key={run.id} className="flex items-center gap-2 text-sm">
                    <StatusBadge state={run.state} />
                    <Link to={`/processing/${run.id}`} className="text-primary underline">
                      {new Date(run.requested_at).toLocaleString()}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm text-muted-foreground">
            {detail.width && detail.height ? (
              <>
                <dt>Size</dt>
                <dd>
                  {detail.width} × {detail.height} px
                  {detail.size_bytes !== null ? `, ${kilobytes(detail.size_bytes)}` : ''}
                </dd>
              </>
            ) : null}
            {detail.original_filename ? (
              <>
                <dt>File</dt>
                <dd className="break-all">{detail.original_filename}</dd>
              </>
            ) : null}
            <dt>Kept</dt>
            <dd>{detail.storage_mode === 'MANAGED' ? 'In your library' : 'Where it was'}</dd>
          </dl>
        </div>
      </div>
    </section>
  )
}
