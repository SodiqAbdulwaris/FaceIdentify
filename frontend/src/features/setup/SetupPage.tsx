import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { keys } from '@/api/keys'
import type { ModeOption } from '@/api/types'
import { Panel } from '@/app/Panel'
import { useBackend } from '@/app/useBackend'
import { Button } from '@/components/ui/button'
import {
  chooseModels,
  inShell,
  libraryRoot,
  librarySetByEnvironment,
} from '@/native/backend'
import { errorMessage } from '../library/messages'
import { OneDriveWarning, PickedInOneDrive } from '../OneDriveWarning'
import { useLibraryPick } from '../useLibraryPick'

const megabytes = (bytes: number) => `${(bytes / 1e6).toFixed(1)} MB`
const modeName = (mode: string) => (mode === 'ASSISTED' ? 'Assisted' : 'Automatic')

/**
 * First-run setup: downloaded or locally imported verified face models,
 * how automatic recognition is, and what the app found. Each step can be done on its own and in any
 * order; everything else in the app works without them.
 */
export function SetupPage() {
  return (
    <div className="flex w-full max-w-3xl flex-col gap-10">
      <Panel>
        <h1>Set up recognition</h1>
        <p className="text-pretty">
          Where your library is, the face models, and how sure the app must be. Each step can be
          done on its own.
        </p>
      </Panel>
      <LibraryStep />
      <ModelsStep />
      <ModeStep />
      <CheckStep />
    </div>
  )
}

function LibraryStep() {
  const current = useQuery({ queryKey: ['library-root'], queryFn: libraryRoot })
  const fixed = useQuery({
    queryKey: ['library-set-by-environment'],
    queryFn: librarySetByEnvironment,
  })
  const { saved, waiting, failed, busy, opener, retry, choose, keepAnyway } = useLibraryPick()

  return (
    <section aria-labelledby="library-heading" className="flex flex-col gap-3">
      <h2 id="library-heading" className="text-lg font-medium">
        Where your library is kept
      </h2>
      <p>
        Your pictures, people and everything the app remembers live in one folder
        {current.data ? (
          <>
            : <code className="break-all">{current.data}</code>
          </>
        ) : null}
        .{' '}
        {fixed.data
          ? 'The FACEIDENTIFY_LIBRARY_ROOT setting on this computer names this folder. To use another one, change or remove that setting, then restart FaceIdentify.'
          : 'You can keep it as it is or choose another place: the app makes its own FaceIdentify folder there.'}
      </p>
      <OneDriveWarning />
      {inShell() && !fixed.data ? (
        <div>
          <Button ref={opener} variant="outline" disabled={busy} onClick={() => void choose()}>
            Choose another folder…
          </Button>
        </div>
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
          Saved: <code className="break-all">{saved}</code>. It is used after you restart
          FaceIdentify; nothing is moved for you.
        </p>
      ) : null}
      {failed ? (
        <p role="alert">That folder could not be used. Try again, or choose another one.</p>
      ) : null}
    </section>
  )
}

function ModelsStep() {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const models = useQuery({ queryKey: keys.models, queryFn: endpoints.models })
  const progress = useQuery({
    queryKey: ['model-download-progress'],
    queryFn: endpoints.modelDownloadProgress,
    refetchInterval: 2000,
    retry: false,
  })
  const [path, setPath] = useState('')
  const [accepted, setAccepted] = useState(false)
  const [dialogError, setDialogError] = useState<string | null>(null)
  const install = useMutation({
    mutationFn: () => endpoints.installModels(path.trim()),
    onSuccess: async () => {
      download.reset()
      await queryClient.invalidateQueries({ queryKey: keys.models })
      await queryClient.invalidateQueries({ queryKey: keys.readiness })
      await queryClient.invalidateQueries({ queryKey: ['model-download-progress'] })
    },
  })
  const download = useMutation({
    mutationFn: endpoints.downloadModels,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.models })
      await queryClient.invalidateQueries({ queryKey: keys.readiness })
    },
  })
  const phase = progress.data?.phase
  const downloading = phase === 'downloading' || phase === 'verifying_installing'
  useEffect(() => {
    if (phase === 'completed' || phase === 'failed') {
      void queryClient.invalidateQueries({ queryKey: keys.models })
      void queryClient.invalidateQueries({ queryKey: keys.readiness })
    }
  }, [phase, queryClient])

  async function choose(kind: 'zip' | 'folder') {
    setDialogError(null)
    try {
      const picked = await chooseModels(kind)
      if (picked !== null) setPath(picked)
    } catch {
      setDialogError('The file dialog could not be opened. Type the path instead.')
    }
  }

  if (models.data === undefined) return <section aria-label="Face models">Loading…</section>
  const state = models.data
  return (
    <section aria-labelledby="models-heading" className="flex flex-col gap-3">
      <h2 id="models-heading" className="text-lg font-medium">
        1. Face models
      </h2>
      <p>
        FaceIdentify uses face models that are not included with the app. They come under this
        licence: <em>{state.licence}</em>. They are published at {state.source_url} (the file{' '}
        <code>buffalo_l.zip</code>).
      </p>
      <p>
        The app checks each file against the size and checksum it expects before it installs it:
      </p>
      <ul className="list-disc pl-6 text-sm">
        {state.files.map((file) => (
          <li key={file.name}>
            <code>{file.name}</code>, {megabytes(file.size_bytes)}, SHA-256{' '}
            <code className="break-all">{file.sha256}</code>
          </li>
        ))}
      </ul>
      {phase === 'downloading' && progress.data ? (
        <div>
          <label htmlFor="model-download-progress">Downloading model archive</label>
          <progress
            id="model-download-progress"
            value={progress.data.received_bytes}
            max={progress.data.total_bytes}
          />
          <p>
            {megabytes(progress.data.received_bytes)} of {megabytes(progress.data.total_bytes)}{' '}
            downloaded
          </p>
        </div>
      ) : null}
      {phase === 'verifying_installing' ? (
        <p role="status">Verifying and installing models…</p>
      ) : null}
      {phase === 'failed' && !download.isError ? (
        <p role="alert">The model download did not finish. You can try again.</p>
      ) : null}
      {progress.isError && download.isPending ? (
        <p role="status">Progress is unavailable; the download may still be running.</p>
      ) : null}
      {download.isError ? <p role="alert">{errorMessage(download.error)}</p> : null}
      {state.installed &&
      (downloading || download.isPending || progress.isPending) ? null : state.installed &&
        phase !== 'failed' &&
        !download.isError ? (
        <p role="status" className="font-medium">
          The face models are installed.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          <p>Download the supported archive from InsightFace (about 289 MB), or import it below.</p>
          <p>
            Installation also needs free space for temporary files while the models are verified.
          </p>
          <p>
            If setup is interrupted or the app closes during setup, temporary model files may
            remain. The installation guide explains how to find them after the app is closed.
          </p>
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              checked={accepted}
              onChange={(event) => setAccepted(event.target.checked)}
            />
            <span>I accept the non-commercial research terms for these models.</span>
          </label>
          <div>
            <Button
              disabled={!accepted || download.isPending || downloading || install.isPending}
              onClick={() => download.mutate()}
            >
              {download.isPending || downloading ? 'Downloading models…' : 'Download models'}
            </Button>
          </div>
          <label className="flex flex-col gap-1">
            <span>The downloaded zip, or the folder you unpacked it into</span>
            <input
              className="rounded-md border px-2 py-1"
              value={path}
              onChange={(event) => setPath(event.target.value)}
            />
          </label>
          <div className="flex flex-wrap gap-2">
            {inShell() ? (
              <>
                <Button variant="outline" onClick={() => void choose('zip')}>
                  Choose the zip…
                </Button>
                <Button variant="outline" onClick={() => void choose('folder')}>
                  Choose the folder…
                </Button>
              </>
            ) : null}
            <Button
              disabled={
                path.trim() === '' || install.isPending || download.isPending || downloading
              }
              onClick={() => install.mutate()}
            >
              {install.isPending ? 'Installing…' : 'Install the models'}
            </Button>
          </div>
          {dialogError ? <p role="alert">{dialogError}</p> : null}
          {install.isError ? <p role="alert">{errorMessage(install.error)}</p> : null}
        </div>
      )}
    </section>
  )
}

function ModeStep() {
  const { endpoints } = useBackend()
  const queryClient = useQueryClient()
  const mode = useQuery({ queryKey: keys.recognitionMode, queryFn: endpoints.recognitionMode })
  const [picked, setPicked] = useState<ModeOption['mode'] | null>(null)
  const save = useMutation({
    mutationFn: (option: ModeOption) =>
      endpoints.chooseRecognitionMode(option.mode, String(option.policy.version)),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.recognitionMode })
      await queryClient.invalidateQueries({ queryKey: keys.readiness })
    },
  })

  if (mode.data === undefined) return <section aria-label="Recognition mode">Loading…</section>
  const { options } = mode.data
  const selected = picked ?? (mode.data.mode === 'AUTOMATIC' ? 'AUTOMATIC' : 'ASSISTED')
  const chosen = options.find((option) => option.mode === selected) ?? options[0]
  return (
    <section aria-labelledby="mode-heading" className="flex flex-col gap-3">
      <h2 id="mode-heading" className="text-lg font-medium">
        2. How recognition works
      </h2>
      {mode.data.mode === 'CUSTOM' ? (
        <p role="status">
          A recognition policy that this app did not write is installed. It is used as it is and the
          app will not change it.
        </p>
      ) : (
        <>
          <p role="status">
            {mode.data.mode === 'NONE'
              ? 'You have not chosen yet: until you do, faces are not processed.'
              : `Current choice: ${modeName(mode.data.mode)}.`}
          </p>
          <fieldset className="flex flex-col gap-2">
            <legend className="sr-only">Recognition mode</legend>
            {options.map((option) => (
              <label key={option.mode} className="flex items-start gap-2">
                <input
                  type="radio"
                  name="mode"
                  checked={selected === option.mode}
                  disabled={save.isPending}
                  onChange={() => {
                    save.reset()
                    setPicked(option.mode)
                  }}
                />
                <span>
                  <strong>{modeName(option.mode)}</strong>: {option.description}
                </span>
              </label>
            ))}
          </fieldset>
          <details>
            <summary>Exactly what will be saved</summary>
            <pre className="overflow-auto text-xs">{JSON.stringify(chosen.policy, null, 2)}</pre>
          </details>
          <div>
            <Button disabled={save.isPending} onClick={() => save.mutate(chosen)}>
              Use {modeName(chosen.mode)} recognition
            </Button>
          </div>
          {save.isSuccess ? (
            <p role="status">Recognition mode saved: {modeName(save.variables.mode)}.</p>
          ) : null}
          {save.isError ? <p role="alert">{errorMessage(save.error)}</p> : null}
        </>
      )}
    </section>
  )
}

const CHECKS: { key: string; label: string; ready: string; waiting: string }[] = [
  {
    key: 'runtime_package',
    label: 'Face models',
    ready: 'installed and registered',
    waiting: 'not installed yet (step 1)',
  },
  {
    key: 'processing_policy',
    label: 'Recognition mode',
    ready: 'chosen',
    waiting: 'not chosen yet (step 2)',
  },
]

function CheckStep() {
  const { endpoints } = useBackend()
  const readiness = useQuery({ queryKey: keys.readiness, queryFn: endpoints.readiness })
  const capabilities = readiness.data?.capabilities ?? {}
  const provider = capabilities.execution_provider
  const device = capabilities.execution_device
  const fallback = capabilities.provider_fallback
  return (
    <section aria-labelledby="check-heading" className="flex flex-col gap-2">
      <h2 id="check-heading" className="text-lg font-medium">
        3. What the app found
      </h2>
      <ul className="list-disc pl-6">
        {CHECKS.map((check) => (
          <li key={check.key}>
            {check.label}: {capabilities[check.key] === 'READY' ? check.ready : check.waiting}
          </li>
        ))}
      </ul>
      <h3 className="font-medium">Processing device</h3>
      <div role="status" aria-atomic="true">
        {readiness.isFetching ? (
          <p>Checking device information…</p>
        ) : readiness.isError ? (
          <p>Device information is unavailable. Try refreshing.</p>
        ) : readiness.isPending ? (
          <p>Checking device information…</p>
        ) : provider === 'NOT_STARTED' ? (
          <p>No model processing has been reported yet.</p>
        ) : !provider ? (
          <p>Device information is unavailable from this backend.</p>
        ) : (
          <>
            <p>
              Last reported provider(s): {provider}. Reported device(s):{' '}
              {device && device !== 'NOT_STARTED' ? device : 'unavailable'}.
            </p>
            <p>
              {fallback === 'ACTIVE'
                ? 'A fallback provider was used for at least one reported stage.'
                : fallback === 'NONE'
                  ? 'No fallback was reported for these stages.'
                  : 'Fallback status is unavailable.'}
            </p>
            <p>
              These are the last successful results for each model stage and may be from different
              times. A reported adapter name may be inferred from selection settings rather than
              independently verified. A provider name may appear when the device is unknown. This
              does not show where every model operation ran.
            </p>
          </>
        )}
      </div>
      <div>
        <Button
          variant="outline"
          disabled={readiness.isFetching}
          onClick={() => void readiness.refetch()}
        >
          Refresh device information
        </Button>
      </div>
      <p>
        CPU/GPU selection is automatic. There is no in-app switch, including during a running job;
        restarting the app does not add one.
      </p>
    </section>
  )
}
