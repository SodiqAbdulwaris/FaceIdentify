import { useEffect, useRef } from 'react'
import { Button } from '@/components/ui/button'
import type { FolderChoice } from '@/native/backend'
import { counted } from './messages'

const size = (bytes: number) =>
  bytes < 1e9 ? `${Math.max(1, Math.round(bytes / 1e6))} MB` : `${(bytes / 1e9).toFixed(1)} GB`

/** What the picked folder holds, and whether to import it: a folder can hold far more than meant. */
export function FolderQuestion({
  choice,
  onImport,
  onCancel,
}: {
  choice: FolderChoice
  onImport: () => void
  onCancel: () => void
}) {
  const { folder, files, videos, bytes, unsupported, unreadable } = choice
  const photos = files.length - videos
  const empty = files.length === 0
  const what = [
    photos > 0 ? counted(photos, 'photo', 'photos') : '',
    videos > 0 ? counted(videos, 'video', 'videos') : '',
  ].filter(Boolean)
  const details = [
    empty
      ? ''
      : `They are copied into your library, up to ${size(bytes)}. Any it already has are left out. Your own files are not changed.`,
    unsupported > 0
      ? `${counted(unsupported, 'picture is', 'pictures are')} of a kind FaceIdentify cannot read (HEIC, GIF or TIFF).`
      : '',
    unreadable > 0
      ? `${counted(unreadable, 'folder or file', 'folders or files')} could not be read.`
      : '',
  ].filter(Boolean)
  // The question takes the focus, not its button: it is read out, and a key pressed meanwhile does
  // not start an import.
  const question = useRef<HTMLDivElement>(null)
  useEffect(() => question.current?.focus(), [])

  return (
    <div
      role="group"
      aria-label="Import a folder"
      className="flex flex-col gap-3 rounded-lg border p-4"
    >
      <div ref={question} tabIndex={-1} className="flex flex-col gap-3 outline-none">
        <p>
          {empty ? 'No photos or videos to import were found in ' : `Import ${what.join(' and ')} from `}
          <code className="break-all">{folder}</code>
          {empty ? '.' : ' and its subfolders?'}
        </p>
        {details.length > 0 ? (
          <p className="text-sm text-muted-foreground">{details.join(' ')}</p>
        ) : null}
      </div>
      <div className="flex gap-2">
        {empty ? null : <Button onClick={onImport}>Import</Button>}
        <Button variant="outline" onClick={onCancel}>
          {empty ? 'Close' : 'Cancel'}
        </Button>
      </div>
    </div>
  )
}
