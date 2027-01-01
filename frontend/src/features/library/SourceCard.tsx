import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { keys } from '@/api/keys'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import type { SourceSummary } from '@/api/types'
import { StatusBadge } from '../StatusBadge'
import { canProcess } from '../status'
import { useSourceImage } from '../useSourceImage'
import { PermanentDelete } from '../source/PermanentDelete'
import { errorMessage } from './messages'

interface Props {
  source: SourceSummary
  /** The card is in the recycle bin: it offers Restore, and no processing. */
  recycled?: boolean
  /** What to tell the person: a message when a request failed, null to clear it. */
  onNotice: (message: string | null) => void
}

export function SourceCard({ source, recycled = false, onNotice }: Props) {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  // Deleted for good: the card goes at once, whatever the list refetch does next.
  const [gone, setGone] = useState(false)
  const missing = source.availability !== 'AVAILABLE'
  // A video's bytes are not a picture: it gets a placeholder instead of a broken image.
  const isVideo = source.type === 'VIDEO'
  const image = useSourceImage(source.id, !missing && !gone && !isVideo, true)
  // One request per card, so a second click elsewhere cannot make this button look idle again.
  const process = useMutation({
    mutationFn: () => endpoints.processSource(source.id),
    onSuccess: () => onNotice(null),
    onError: (error) => onNotice(errorMessage(error)),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.sources }),
        queryClient.invalidateQueries({ queryKey: keys.runs }),
      ]),
  })

  const move = useMutation({
    mutationFn: async () => {
      if (recycled) await endpoints.restoreSource(source.id)
      else await endpoints.recycleSource(source.id)
    },
    onSuccess: () => onNotice(null),
    onError: (error) => onNotice(errorMessage(error)),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.sources }),
        queryClient.invalidateQueries({ queryKey: keys.source(source.id) }),
        queryClient.invalidateQueries({ queryKey: ['identity'] }),
      ]),
  })

  if (gone) return null
  return (
    <li className="flex flex-col overflow-hidden rounded-lg border bg-card">
      <Link to={`/library/source/${source.id}`} className="block aspect-[4/3] bg-muted">
        {isVideo && !missing ? (
          <span
            className="flex size-full items-center justify-center p-2 text-center text-sm text-muted-foreground"
            role="img"
            aria-label={`${source.display_name} (a video)`}
          >
            Video
          </span>
        ) : image.url ? (
          <img src={image.url} alt={source.display_name} className="size-full object-cover" />
        ) : (
          <span className="flex size-full items-center justify-center p-2 text-center text-xs text-muted-foreground">
            {missing ? 'The file is missing' : image.isError ? 'Could not load' : 'Loading…'}
          </span>
        )}
      </Link>
      <div className="flex flex-1 flex-col gap-2 p-3">
        <Link
          to={`/library/source/${source.id}`}
          className="truncate text-sm font-medium hover:underline"
          title={source.display_name}
        >
          {source.display_name}
        </Link>
        {recycled ? (
          <PermanentDelete
            sourceId={source.id}
            name={source.display_name}
            onNotice={onNotice}
            onGone={() => setGone(true)}
            compact
          />
        ) : null}
        <div className="mt-auto flex flex-col items-start gap-2">
          <StatusBadge state={source.processing_status} />
          {/* a row of its own that wraps: a card is only 12rem wide at the narrowest */}
          <div className="flex flex-wrap gap-2">
            {recycled ? (
              <Button
                size="sm"
                variant="outline"
                disabled={move.isPending}
                onClick={() => move.mutate()}
                aria-label={`Restore ${source.display_name}`}
              >
                Restore
              </Button>
            ) : canProcess(source.processing_status) && !missing ? (
              <Button
                size="sm"
                variant="outline"
                disabled={process.isPending}
                onClick={() => process.mutate()}
                aria-label={`Process ${source.display_name}`}
              >
                Process
              </Button>
            ) : null}
            {recycled ? null : (
              <Button
                size="sm"
                variant="ghost"
                disabled={move.isPending}
                onClick={() => move.mutate()}
                aria-label={`Move ${source.display_name} to the recycle bin`}
              >
                Recycle
              </Button>
            )}
          </div>
        </div>
      </div>
    </li>
  )
}
