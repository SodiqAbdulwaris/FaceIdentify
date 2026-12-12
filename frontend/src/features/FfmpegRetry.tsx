import { useMutation } from '@tanstack/react-query'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import { errorMessage } from './library/messages'

export function FfmpegRetry({ onReady }: { onReady: () => void }) {
  const { endpoints } = useBackend()
  const retry = useMutation({ mutationFn: endpoints.retryFfmpeg, onSuccess: onReady })

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        type="button"
        variant="outline"
        disabled={retry.isPending}
        onClick={() => retry.mutate()}
      >
        {retry.isPending ? 'Retrying video and camera support…' : 'Retry video and camera support'}
      </Button>
      {retry.isError ? <p role="alert">{errorMessage(retry.error)}</p> : null}
    </div>
  )
}
