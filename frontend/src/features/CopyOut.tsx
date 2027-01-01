import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { chooseExportFolder } from '@/native/backend'
import { whileWorking } from '@/state/ui'
import { counted, errorMessage } from './library/messages'

export interface Originals {
  items: { id: string; name: string }[]
  /** Videos that are left out: they can be very large, and each can be copied from its own page. */
  videos: number
}

/**
 * Copy originals to a folder the person picks, one by one, never over a file that is there. Stop, or
 * leaving the page, ends it after the file in hand; going on later adds only what is missing.
 */
export function CopyOut({ label, find }: { label: string; find: () => Promise<Originals> }) {
  const { endpoints } = useBackend()
  const [progress, setProgress] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const stop = useRef(false)
  useEffect(() => {
    stop.current = false
    return () => {
      stop.current = true
    }
  }, [])

  const copy = useMutation({
    mutationFn: async () => {
      stop.current = false
      setResult(null)
      const folder = await chooseExportFolder()
      if (folder === null) return null
      return whileWorking(async () => {
        setProgress('Looking for the photos…')
        const { items, videos } = await find()
        let copied = 0
        let already = 0
        const failed: string[] = []
        for (const [index, { id, name }] of items.entries()) {
          if (stop.current) break
          setProgress(`Copying ${index + 1} of ${items.length}…`)
          try {
            if ((await endpoints.exportSource(id, folder)).already_there) already += 1
            else copied += 1
          } catch (error) {
            failed.push(`${name}: ${errorMessage(error)}`)
          }
        }
        const left = items.length - copied - already - failed.length
        return [
          `Copied ${counted(copied, 'file', 'files')} to ${folder}.`,
          already > 0 ? `${already} ${already === 1 ? 'was' : 'were'} there already.` : '',
          failed.length > 0 ? `${failed.length} could not be copied (${failed[0]})` : '',
          left > 0 ? `Stopped: ${left} not copied.` : '',
          videos > 0
            ? `${counted(videos, 'video was', 'videos were')} left out: copy a video from its own page.`
            : '',
        ]
          .filter(Boolean)
          .join(' ')
      })
    },
    onSuccess: setResult,
    onError: (error) => setResult(errorMessage(error)),
    onSettled: () => setProgress(null),
  })

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="outline" disabled={copy.isPending} onClick={() => copy.mutate()}>
        {progress ?? label}
      </Button>
      {progress === null ? null : (
        <Button
          variant="outline"
          onClick={() => {
            stop.current = true
          }}
        >
          Stop
        </Button>
      )}
      <p role="status" className="text-sm break-words text-muted-foreground">
        {result}
      </p>
    </div>
  )
}
