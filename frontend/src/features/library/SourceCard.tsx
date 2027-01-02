import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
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
  // (the picture is cropped nearer its top, where faces mostly are)
  return (
    <li className="flex min-w-0 flex-col gap-2">
      <Link to={`/library/source/${source.id}`} className="block aspect-[4/3] overflow-hidden rounded-lg bg-muted">
        {isVideo && !missing ? (
          <span
            className="flex size-full items-center justify-center p-2 text-center text-sm text-muted-foreground"
            role="img"
            aria-label={`${source.display_name} (a video)`}
          >
            Video
          </span>
        ) : image.url ? (
          <img src={image.url} alt={source.display_name} className="size-full object-cover object-[50%_20%]" />
        ) : (
          <span className="flex size-full items-center justify-center p-2 text-center text-xs text-muted-foreground">
            {missing ? 'The file is missing' : image.isError ? 'Could not load' : 'Loading…'}
          </span>
        )}
      </Link>
      <div className="flex items-center gap-1">
        <Link
          to={`/library/source/${source.id}`}
          className="min-w-0 flex-1 truncate font-medium hover:underline"
          title={source.display_name}
        >
          {source.display_name}
        </Link>
        {recycled ? null : (
          <Button
            size="icon-sm"
            variant="ghost"
            className="text-muted-foreground"
            disabled={move.isPending}
            onClick={() => move.mutate()}
            title="Move to the recycle bin"
            aria-label={`Move ${source.display_name} to the recycle bin`}
          >
            <Trash2 aria-hidden />
          </Button>
        )}
      </div>
      {recycled ? (
        <div className="flex flex-col items-start">
          <PermanentDelete
            sourceId={source.id}
            name={source.display_name}
            onNotice={onNotice}
            onGone={() => setGone(true)}
            compact
          />
        </div>
      ) : null}
      {/* (a row that wraps: a photo can be narrow) */}
      <div className="flex flex-wrap items-center gap-2">
        {/* (most photos are done: only the others say where they are) */}
        {source.processing_status === 'COMPLETED' ? (
          <span className="sr-only">Done</span>
        ) : (
          <StatusBadge state={source.processing_status} />
        )}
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
      </div>
    </li>
  )
}
