import { useQuery } from '@tanstack/react-query'
import type { ReactNode, Ref } from 'react'
import { Button } from '@/components/ui/button'
import { libraryInOneDrive } from '@/native/backend'

/** Says that OneDrive may upload the library, when its folder is one that OneDrive syncs. */
export function OneDriveWarning({ children }: { children?: ReactNode }) {
  const synced = useQuery({ queryKey: ['library-in-onedrive'], queryFn: libraryInOneDrive })
  if (!synced.data) return null
  return (
    <p role="status" aria-label="Library in OneDrive" className="rounded-md border px-3 py-2 text-sm">
      Your library is in a OneDrive folder, so your pictures and face data may be uploaded to
      Microsoft. To keep them only on this computer, use a folder outside OneDrive. {children}
    </p>
  )
}

/** The answer asked for when the folder just picked is inside OneDrive. Nothing is saved yet. */
export function PickedInOneDrive({
  folder,
  saved,
  busy,
  retry,
  onPickAnother,
  onUseAnyway,
}: {
  folder: string
  /** The folder already saved, if any: it may be this one, picked again. */
  saved: string | null
  busy: boolean
  retry: Ref<HTMLButtonElement>
  onPickAnother: () => void
  onUseAnyway: () => void
}) {
  return (
    <div
      role="alert"
      aria-label="Picked folder in OneDrive"
      className="flex flex-col gap-2 rounded-md border px-3 py-2 text-sm"
    >
      <p>
        <code className="break-all">{folder}</code> is in a OneDrive folder, so your pictures and
        face data may be uploaded to Microsoft.{' '}
        {folder === saved ? 'This folder is already saved.' : 'This folder is not saved yet.'}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={busy} onClick={onPickAnother}>
          Pick a different folder
        </Button>
        <Button ref={retry} variant="outline" disabled={busy} onClick={onUseAnyway}>
          Use it anyway
        </Button>
      </div>
    </div>
  )
}
