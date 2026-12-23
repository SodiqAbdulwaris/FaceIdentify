import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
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
