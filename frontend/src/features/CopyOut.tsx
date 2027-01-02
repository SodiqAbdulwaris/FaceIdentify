import { useMutation } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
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
export function CopyOut({
  label,
  find,
}: {
  label: string
  find: (stopped: () => boolean) => Promise<Originals>
}) {
  const { endpoints } = useBackend()
  const [progress, setProgress] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const [canStop, setCanStop] = useState(false)
  const stop = useRef(false)
  // Stop goes by itself: a keyboard user who is on it then is moved to the button that stays.
  const main = useRef<HTMLButtonElement>(null)
  const keepFocus = useCallback((button: HTMLButtonElement | null) => {
    if (button === null) return
    return () => {
      if (document.activeElement === button) main.current?.focus()
    }
  }, [])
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
        setCanStop(true)
        setResult(`Copying to ${folder}. Stay on this page until it is done.`)
        const { items, videos } = await find(() => stop.current)
        if (stop.current) return 'Stopped: nothing was copied.'
        setCanStop(items.length > 1) // (one file is always finished)
        let copied = 0
        let already = 0
        const failed: string[] = []
        let reason = ''
        for (const [index, { id, name }] of items.entries()) {
          if (stop.current) break
          setProgress(`Copying ${index + 1} of ${items.length}…`)
          try {
            if ((await endpoints.exportSource(id, folder)).already_there) already += 1
            else copied += 1
          } catch (error) {
            failed.push(name)
            reason ||= errorMessage(error)
          }
        }
        const left = items.length - copied - already - failed.length
        return [
          `Copied ${counted(copied, 'file', 'files')} to ${folder}.`,
          already > 0 ? `${already} ${already === 1 ? 'was' : 'were'} there already.` : '',
          failed.length > 0
            ? `${failed.length} could not be copied: ${failed.slice(0, 5).join(', ')}${failed.length > 5 ? ` and ${failed.length - 5} more` : ''} (${reason})`
            : '',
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
    onSettled: () => {
      setProgress(null)
      setCanStop(false)
    },
  })

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        ref={main}
        variant="outline"
        // (not `disabled`: a browser takes focus off a button that becomes disabled)
        aria-disabled={copy.isPending}
        className={copy.isPending ? 'opacity-50' : undefined}
        onClick={() => {
          if (!copy.isPending) copy.mutate()
        }}
      >
        {progress ?? label}
      </Button>
      {canStop ? (
        <Button
          ref={keepFocus}
          variant="outline"
          onClick={() => {
            stop.current = true
            setProgress('Stopping…')
          }}
        >
          Stop
        </Button>
      ) : null}
      <p role="status" className="text-sm break-words text-muted-foreground">
        {result}
      </p>
    </div>
  )
}
