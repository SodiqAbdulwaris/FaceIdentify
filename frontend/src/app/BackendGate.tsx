// Shows the user what the backend is doing until it is ready: the shell starting it, then the
// library opening (the backend opens it after it is already serving). Children render only when
// the library can be used.

import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { keys } from '@/api/keys'
import { Button } from '@/components/ui/button'
import { PickedInOneDrive } from '@/features/OneDriveWarning'
import { useLibraryPick } from '@/features/useLibraryPick'
import { backendStatus, inShell, libraryRoot, restartApp } from '@/native/backend'
import { BackendProvider } from './BackendProvider'
import { useBackend } from './useBackend'
import { EventsBridge } from './EventsBridge'

const POLL_MS = 500

function Notice({ title, detail }: { title: string; detail?: string }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-2 p-8 text-center">
      <h1 className="text-2xl font-semibold">{title}</h1>
      {detail ? <p className="max-w-xl text-muted-foreground">{detail}</p> : null}
    </main>
  )
}

// What stopped the library from opening (the class name the backend reports), for the person.
const LIBRARY_FAILURES: Record<string, { title: string; detail: string }> = {
  LibraryProfileMismatchError: {
    title: 'This library uses a different app profile',
    detail:
      'Development and real libraries must stay separate. Choose a different folder for this installation.',
  },
  LibraryLockedError: {
    title: 'Your library is already open',
    detail:
      'Another FaceIdentify is using this library, on this computer or on another one. Close it, then try again.',
  },
  InvalidLibraryRootError: {
    title: 'This folder cannot be used for the library',
    detail: 'Choose another folder for it.',
  },
  DatabaseNewerThanApplicationError: {
    title: 'This library needs a newer FaceIdentify',
    detail:
      'A newer version has used it. Install that version to open it again. This one has not changed it.',
  },
  ForeignDatabaseError: {
    title: 'This folder is not a FaceIdentify library',
    detail: 'It holds a database that another program made. It has not been changed.',
  },
}

const LIBRARY_MISSING = {
  title: 'Your library folder cannot be found',
  detail:
    'It may be on a drive that is not connected, or it was moved or renamed. Put it back, then try again.',
}

/** A start that failed, which folder it was about, and what the person can do. */
function StartFailure({ title, detail }: { title: string; detail: string }) {
  const { saved, waiting, failed, busy, opener, retry, choose, keepAnyway } = useLibraryPick()
  const folder = useQuery({ queryKey: ['library-root'], queryFn: libraryRoot }).data

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-3 p-8 text-center">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="max-w-xl text-muted-foreground">{detail}</p>
      {folder ? <code className="max-w-xl text-sm break-all">{folder}</code> : null}
      {inShell() ? (
        <>
          <div className="flex flex-wrap justify-center gap-2">
            <Button disabled={busy} onClick={() => void restartApp()}>
              {saved === null ? 'Try again' : 'Restart FaceIdentify'}
            </Button>
            <Button variant="outline" ref={opener} disabled={busy} onClick={() => void choose()}>
              Choose another library folder
            </Button>
          </div>
          <p className="max-w-xl text-sm text-muted-foreground">
            Choosing another folder does not move or delete this library.
          </p>
        </>
      ) : null}
      {waiting !== null ? (
        <PickedInOneDrive
          folder={waiting}
          saved={saved}
          busy={busy}
          retry={retry}
          onPickAnother={() => void choose()}
          onUseAnyway={() => void keepAnyway()}
        />
      ) : null}
      {saved !== null ? (
        <p role="status">
          Folder saved. Restart FaceIdentify to open it. If FACEIDENTIFY_LIBRARY_ROOT is set, change
          or remove that override before restarting.
        </p>
      ) : null}
      {failed ? <p role="alert">The folder could not be saved. Please try again.</p> : null}
    </main>
  )
}

export function BackendGate({ children }: { children: ReactNode }) {
  const status = useQuery({
    queryKey: ['backend-status'],
    queryFn: backendStatus,
    refetchInterval: (query) => (query.state.data?.state === 'starting' ? POLL_MS : false),
    retry: false,
  })

  if (status.isError) {
    return <Notice title="FaceIdentify could not start" detail={String(status.error)} />
  }
  if (status.data === undefined || status.data.state === 'starting') {
    return <Notice title="Starting FaceIdentify…" />
  }
  if (status.data.state === 'failed') {
    return <StartFailure title="FaceIdentify could not start" detail={status.data.error} />
  }
  if (status.data.state === 'library_missing') return <StartFailure {...LIBRARY_MISSING} />
  return (
    <BackendProvider connection={status.data.connection}>
      <LibraryGate>{children}</LibraryGate>
    </BackendProvider>
  )
}

function LibraryGate({ children }: { children: ReactNode }) {
  const { endpoints } = useBackend()
  const readiness = useQuery({
    queryKey: keys.readiness,
    queryFn: endpoints.readiness,
    refetchInterval: (query) =>
      query.state.data?.state === 'INITIALIZING' || query.state.status === 'error'
        ? POLL_MS
        : false,
    retry: true,
    retryDelay: POLL_MS,
  })

  const state = readiness.data?.state
  if (state === 'READY' || state === 'DEGRADED') {
    const capabilities = readiness.data?.capabilities ?? {}
    // Only the real profile reports these; a missing one is not a reason to show the notice.
    const unfinished =
      capabilities.runtime_package === 'UNAVAILABLE' ||
      capabilities.processing_policy === 'UNAVAILABLE'
    return (
      <>
        <EventsBridge />
        {unfinished ? (
          <p role="note" className="border-b bg-amber-50 px-4 py-2 text-sm text-amber-950">
            Recognition is not set up yet, so pictures are not processed.{' '}
            <a className="underline" href="#/setup">
              Finish setting it up
            </a>
          </p>
        ) : null}
        {children}
      </>
    )
  }
  if (state === 'FAILED') {
    const failure = readiness.data?.failure ?? 'unknown'
    return (
      <StartFailure
        {...(LIBRARY_FAILURES[failure] ?? {
          title: 'Your library could not be opened',
          detail: `Try again. If it keeps happening, the reason is: ${failure}`,
        })}
      />
    )
  }
  return <Notice title="Opening your library…" />
}
