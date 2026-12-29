import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { LibraryChoice } from '@/native/backend'
import { apiError, failure, renderApp, type Handler } from '@/test/harness'

const chooseModels = vi.hoisted(() => vi.fn<(kind: 'zip' | 'folder') => Promise<string | null>>())
const chooseLibrary = vi.hoisted(() => vi.fn<() => Promise<LibraryChoice | null>>())
const keepPickedLibrary = vi.hoisted(() => vi.fn<() => Promise<string>>())
const libraryInOneDrive = vi.hoisted(() => vi.fn<() => Promise<boolean>>())
const librarySetByEnvironment = vi.hoisted(() => vi.fn<() => Promise<boolean>>())
vi.mock('@/native/backend', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/native/backend')>()),
  inShell: () => true,
  chooseModels,
  chooseLibrary,
  keepPickedLibrary,
  libraryInOneDrive,
  librarySetByEnvironment,
  libraryRoot: async () => 'C:\\Users\\me\\Documents\\FaceIdentify',
}))

const outside = { library_root: 'D:\\Pictures\\FaceIdentify', in_onedrive: false }
const inside = {
  library_root: 'C:\\Users\\me\\OneDrive\\Pictures\\FaceIdentify',
  in_onedrive: true,
}
const MODELS = '/api/v1/runtime/models'
const MODE = '/api/v1/runtime/recognition-mode'

const files = [
  { name: 'det_10g.onnx', size_bytes: 16_923_827, sha256: 'a'.repeat(64) },
  { name: 'w600k_r50.onnx', size_bytes: 174_383_860, sha256: 'b'.repeat(64) },
]
const models = (installed: boolean) => ({
  package_key: 'insightface-buffalo-l',
  installed,
  licence: 'InsightFace pretrained models: non-commercial research purposes only',
  source_url: 'https://example.test/buffalo_l',
  files,
})
const assisted = {
  mode: 'ASSISTED',
  description: 'Every face after the first waits for you to confirm it.',
  policy: { version: 'buffalo-l-abstain-only-v1', match_threshold: 2.0 },
}
const automatic = {
  mode: 'AUTOMATIC',
  description: 'A clear match is placed automatically.',
  policy: { version: 'buffalo-l-verified-match-v1', match_threshold: 0.45 },
}
const modeState = (mode: string) => ({ mode, options: [assisted, automatic] })
const readiness = (capabilities: Record<string, string> = {}) => ({ state: 'READY', capabilities })

function setup(extra: Handler[] = [], installed = false, mode = 'NONE') {
  return renderApp('/setup', [
    { path: MODELS, respond: models(installed) },
    { path: MODE, respond: modeState(mode) },
    { path: '/readiness', respond: readiness() },
    ...extra,
  ])
}

beforeEach(() => {
  chooseModels.mockReset()
  chooseLibrary.mockReset()
  keepPickedLibrary.mockReset()
  libraryInOneDrive.mockReset().mockResolvedValue(false)
  librarySetByEnvironment.mockReset().mockResolvedValue(false)
})

describe('first-run setup', () => {
  it('can be reopened from the main navigation after setup is complete', async () => {
    const user = userEvent.setup()
    renderApp('/library', [
      {
        path: '/api/v1/sources',
        respond: { items: [], page: { next_cursor: null, has_more: false } },
      },
      { path: MODELS, respond: models(true) },
      { path: MODE, respond: modeState('ASSISTED') },
      { path: '/readiness', respond: readiness() },
    ])

    await user.click(screen.getByRole('link', { name: 'Setup' }))

    expect(await screen.findByRole('heading', { name: 'Set up recognition' })).toBeInTheDocument()
    expect(await screen.findByText('Current choice: Assisted.')).toBeInTheDocument()
  })

  it('shows where the library is kept and saves another folder for the next start', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(outside)
    setup()

    expect(await screen.findByText('C:\\Users\\me\\Documents\\FaceIdentify')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Choose another folder…' }))

    expect(await screen.findByText('D:\\Pictures\\FaceIdentify')).toBeInTheDocument()
    expect(screen.getByText(/used after you restart/)).toBeInTheDocument()
  })

  it('warns when OneDrive uploads the library, and only then', async () => {
    const first = setup()
    await screen.findByText('C:\\Users\\me\\Documents\\FaceIdentify')
    expect(screen.queryByRole('status', { name: 'Library in OneDrive' })).toBeNull()
    first.unmount()

    libraryInOneDrive.mockResolvedValue(true)
    setup()
    expect(await screen.findByRole('status', { name: 'Library in OneDrive' })).toHaveTextContent(
      'may be uploaded to Microsoft',
    )
  })

  it('warns at once about a picked folder in OneDrive and saves nothing until told to', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(inside)
    setup()
    await user.click(await screen.findByRole('button', { name: 'Choose another folder…' }))

    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    expect(warning).toHaveTextContent('may be uploaded to Microsoft')
    expect(warning).toHaveTextContent(inside.library_root)
    expect(screen.queryByText(/used after you restart/)).toBeNull()
    expect(keepPickedLibrary).not.toHaveBeenCalled()
  })

  it('lets the person pick another folder instead of one in OneDrive', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(inside).mockResolvedValueOnce(outside)
    setup()
    await user.click(await screen.findByRole('button', { name: 'Choose another folder…' }))
    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })

    await user.click(within(warning).getByRole('button', { name: 'Pick a different folder' }))

    expect(await screen.findByText(/used after you restart/)).toHaveTextContent(outside.library_root)
    expect(screen.queryByRole('alert', { name: 'Picked folder in OneDrive' })).toBeNull()
    expect(keepPickedLibrary).not.toHaveBeenCalled()
  })

  it('leaves the library as it was when the other pick is cancelled', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(inside).mockResolvedValueOnce(null)
    setup()
    await user.click(await screen.findByRole('button', { name: 'Choose another folder…' }))
    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })

    await user.click(within(warning).getByRole('button', { name: 'Pick a different folder' }))

    await waitFor(() => expect(chooseLibrary).toHaveBeenCalledTimes(2))
    expect(screen.queryByRole('alert', { name: 'Picked folder in OneDrive' })).toBeNull()
    expect(screen.queryByText(/used after you restart/)).toBeNull()
    expect(keepPickedLibrary).not.toHaveBeenCalled()
  })

  it('saves the folder in OneDrive only when the person says to use it anyway', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(inside)
    keepPickedLibrary.mockResolvedValueOnce(inside.library_root)
    setup()
    await user.click(await screen.findByRole('button', { name: 'Choose another folder…' }))
    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })

    await user.click(within(warning).getByRole('button', { name: 'Use it anyway' }))

    expect(await screen.findByText(/used after you restart/)).toHaveTextContent(inside.library_root)
    expect(screen.queryByRole('alert', { name: 'Picked folder in OneDrive' })).toBeNull()
    expect(keepPickedLibrary).toHaveBeenCalledExactlyOnceWith(inside.library_root)
  })

  it('keeps the question open when saving fails, so that it can be tried again', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(inside)
    keepPickedLibrary.mockRejectedValueOnce(new Error('disk')).mockResolvedValueOnce(inside.library_root)
    setup()
    await user.click(await screen.findByRole('button', { name: 'Choose another folder…' }))
    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })

    await user.click(within(warning).getByRole('button', { name: 'Use it anyway' }))
    expect(await screen.findByText('That folder could not be used. Try again, or choose another one.')).toBeInTheDocument()
    expect(screen.getByRole('alert', { name: 'Picked folder in OneDrive' })).toBeInTheDocument()

    const retry = within(screen.getByRole('alert', { name: 'Picked folder in OneDrive' })).getByRole('button', { name: 'Use it anyway' })
    await waitFor(() => expect(retry).toHaveFocus()) // not moved away from the retry
    await user.click(retry)
    expect(await screen.findByText(/used after you restart/)).toBeInTheDocument()
  })

  it('opens one folder dialog at a time', async () => {
    const user = userEvent.setup()
    let finish: (choice: LibraryChoice) => void = () => {}
    chooseLibrary.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
    setup()
    const choose = await screen.findByRole('button', { name: 'Choose another folder…' })

    await user.click(choose)
    await user.click(choose)
    finish(inside)

    await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    expect(chooseLibrary).toHaveBeenCalledOnce()
  })

  it('takes "Use it anyway" once, with the buttons unavailable while it saves', async () => {
    const user = userEvent.setup()
    let finish: (folder: string) => void = () => {}
    chooseLibrary.mockResolvedValueOnce(inside)
    keepPickedLibrary.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
    setup()
    await user.click(await screen.findByRole('button', { name: 'Choose another folder…' }))
    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    const anyway = within(warning).getByRole('button', { name: 'Use it anyway' })

    await user.click(anyway)
    await user.click(anyway)

    expect(anyway).toBeDisabled()
    expect(within(warning).getByRole('button', { name: 'Pick a different folder' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Choose another folder…' })).toBeDisabled()
    finish(inside.library_root)

    expect(await screen.findByText(/used after you restart/)).toBeInTheDocument()
    expect(keepPickedLibrary).toHaveBeenCalledOnce()
    expect(screen.queryByText(/could not be used/)).toBeNull()
  })

  it('puts the keyboard back on the button that opens the picker when the warning closes', async () => {
    const user = userEvent.setup()
    chooseLibrary
      .mockResolvedValueOnce(inside)
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce(inside)
    keepPickedLibrary.mockResolvedValueOnce(inside.library_root)
    setup()
    const opener = await screen.findByRole('button', { name: 'Choose another folder…' })
    await user.click(opener)
    let warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })

    await user.click(within(warning).getByRole('button', { name: 'Pick a different folder' })) // cancelled
    await waitFor(() => expect(opener).toHaveFocus())

    await user.click(opener)
    warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    await user.click(within(warning).getByRole('button', { name: 'Use it anyway' }))
    expect(await screen.findByText(/used after you restart/)).toBeInTheDocument()
    await waitFor(() => expect(opener).toHaveFocus())
  })

  it('says only the picked folder is unsaved when an earlier one was saved', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(outside).mockResolvedValueOnce(inside)
    setup()
    const opener = await screen.findByRole('button', { name: 'Choose another folder…' })
    await user.click(opener)
    await screen.findByText(/used after you restart/)

    await user.click(opener)

    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    expect(warning).toHaveTextContent(`${inside.library_root} is in a OneDrive folder`)
    expect(warning).toHaveTextContent('This folder is not saved yet')
    expect(warning).not.toHaveTextContent('Nothing has been saved')
  })

  it('does not say a folder is unsaved when it is the one that was just saved', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValue(inside)
    keepPickedLibrary.mockResolvedValueOnce(inside.library_root)
    setup()
    const opener = await screen.findByRole('button', { name: 'Choose another folder…' })
    await user.click(opener)
    await user.click(await screen.findByRole('button', { name: 'Use it anyway' }))
    await screen.findByText(/used after you restart/)

    await user.click(opener)

    const warning = await screen.findByRole('alert', { name: 'Picked folder in OneDrive' })
    expect(warning).toHaveTextContent('This folder is already saved')
    expect(warning).not.toHaveTextContent('not saved yet')
  })

  it('offers no other folder while the environment names it, as the choice would not be used', async () => {
    librarySetByEnvironment.mockResolvedValue(true)
    setup()

    expect(await screen.findByText(/FACEIDENTIFY_LIBRARY_ROOT/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Choose another folder…' })).toBeNull()
  })

  it('keeps the library as it is when the dialog is cancelled, and says when it cannot open', async () => {
    const user = userEvent.setup()
    chooseLibrary.mockResolvedValueOnce(null)
    setup()
    const choose = await screen.findByRole('button', { name: 'Choose another folder…' })

    await user.click(choose)
    expect(screen.queryByText(/used after you restart/)).toBeNull()

    chooseLibrary.mockRejectedValueOnce(new Error('no dialog'))
    await user.click(choose)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'That folder could not be used.',
    )
  })

  it('says what the models are, their licence and the exact files it will accept', async () => {
    setup()

    expect(await screen.findByText(/non-commercial research purposes only/)).toBeInTheDocument()
    expect(screen.getByText(/not included with the app/)).toBeInTheDocument()
    expect(screen.getByText(/app closes during setup/)).toBeInTheDocument()
    expect(screen.getByText('det_10g.onnx')).toBeInTheDocument()
    expect(screen.getByText('a'.repeat(64))).toBeInTheDocument()
  })

  it('requires accepting the research terms before downloading', async () => {
    const user = userEvent.setup()
    const { calls } = setup([
      { method: 'POST', path: `${MODELS}/download`, respond: () => models(true) },
    ])
    const button = await screen.findByRole('button', { name: 'Download models' })
    expect(button).toBeDisabled()
    expect(calls.filter((call) => call.path === `${MODELS}/download`)).toHaveLength(0)
    await user.click(
      screen.getByRole('checkbox', { name: /accept the non-commercial research terms/ }),
    )
    await user.click(button)
    await waitFor(() =>
      expect(calls.find((call) => call.path === `${MODELS}/download`)?.body).toEqual({
        accept_research_terms: true,
      }),
    )
  })

  it('allows a failed download to be retried using the keyboard', async () => {
    const user = userEvent.setup()
    let attempts = 0
    let installed = false
    setup([
      { path: MODELS, respond: () => models(installed) },
      {
        method: 'POST',
        path: `${MODELS}/download`,
        respond: () => {
          attempts += 1
          if (attempts === 1) return failure(400, 'MODEL_DOWNLOAD_FAILED', 'Download failed')
          installed = true
          return models(true)
        },
      },
    ])
    const terms = await screen.findByRole('checkbox', {
      name: /accept the non-commercial research terms/,
    })
    const download = screen.getByRole('button', { name: 'Download models' })
    for (let i = 0; i < 20 && document.activeElement !== terms; i += 1) await user.tab()
    expect(terms).toHaveFocus()
    await user.keyboard(' ')
    expect(terms).toBeChecked()
    await user.tab()
    expect(download).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('Download failed')
    await waitFor(() => expect(download).toBeEnabled())
    await user.keyboard('{Enter}')
    expect(await screen.findByText('The face models are installed.')).toBeInTheDocument()
    expect(attempts).toBe(2)
  })

  it('shows a resumed download and disables competing setup actions', async () => {
    setup([
      {
        path: `${MODELS}/download/progress`,
        respond: { phase: 'downloading', received_bytes: 12000000, total_bytes: 288621354 },
      },
    ])

    const bar = await screen.findByRole('progressbar', { name: 'Downloading model archive' })
    expect(bar).toHaveAttribute('value', '12000000')
    expect(screen.getByText('12.0 MB of 288.6 MB downloaded')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Downloading models…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Install the models' })).toBeDisabled()
  })

  it('reports verification without an invented percentage', async () => {
    setup([
      {
        path: `${MODELS}/download/progress`,
        respond: {
          phase: 'verifying_installing',
          received_bytes: 288621354,
          total_bytes: 288621354,
        },
      },
    ])
    expect(await screen.findByText('Verifying and installing models…')).toBeInTheDocument()
    expect(screen.queryByRole('progressbar')).toBeNull()
  })

  it('keeps showing preparation when the package is already published', async () => {
    setup(
      [
        {
          path: `${MODELS}/download/progress`,
          respond: {
            phase: 'verifying_installing',
            received_bytes: 288621354,
            total_bytes: 288621354,
          },
        },
      ],
      true,
    )
    expect(await screen.findByText('Verifying and installing models…')).toBeInTheDocument()
    expect(screen.queryByText('The face models are installed.')).toBeNull()
  })

  it('shows failure and retry even if publication preceded a preparation failure', async () => {
    setup(
      [
        {
          path: `${MODELS}/download/progress`,
          respond: { phase: 'failed', received_bytes: 288621354, total_bytes: 288621354 },
        },
      ],
      true,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('did not finish')
    expect(screen.queryByText('The face models are installed.')).toBeNull()
    expect(screen.getByRole('button', { name: 'Download models' })).toBeInTheDocument()
  })

  it('confirms a successful local import after a download failure, including on return', async () => {
    const user = userEvent.setup()
    let installed = false
    const { router } = setup([
      { path: MODELS, respond: () => models(installed) },
      {
        path: `${MODELS}/download/progress`,
        respond: () => ({
          phase: installed ? 'idle' : 'failed',
          received_bytes: 0,
          total_bytes: 288621354,
        }),
      },
      {
        method: 'POST',
        path: `${MODELS}/install`,
        respond: () => {
          installed = true
          return models(true)
        },
      },
    ])
    expect(await screen.findByRole('alert')).toHaveTextContent('did not finish')
    await user.type(screen.getByLabelText(/downloaded zip, or the folder/), 'C:\\models')
    await user.click(screen.getByRole('button', { name: 'Install the models' }))
    expect(await screen.findByText('The face models are installed.')).toBeInTheDocument()
    await router.navigate('/library')
    await router.navigate('/setup')
    expect(await screen.findByText('The face models are installed.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('installs the models from the path the user typed and then shows them as installed', async () => {
    const user = userEvent.setup()
    let installed = false
    const { calls } = setup([
      { path: MODELS, respond: () => models(installed) },
      {
        method: 'POST',
        path: `${MODELS}/install`,
        respond: () => {
          installed = true
          return models(true)
        },
      },
    ])
    const install = await screen.findByRole('button', { name: 'Install the models' })
    expect(install).toBeDisabled() // nothing to install from yet

    await user.type(screen.getByLabelText(/downloaded zip, or the folder/), 'C:\\dl\\buffalo_l.zip')
    await user.click(install)

    expect(await screen.findByText('The face models are installed.')).toBeInTheDocument()
    expect(calls.find((c) => c.path === `${MODELS}/install`)?.body).toEqual({
      path: 'C:\\dl\\buffalo_l.zip',
    })
  })

  it('fills the path from the native dialog and tells the user when the dialog cannot open', async () => {
    const user = userEvent.setup()
    chooseModels.mockResolvedValueOnce('C:\\picked\\models')
    setup()

    await user.click(await screen.findByRole('button', { name: 'Choose the folder…' }))
    await waitFor(() =>
      expect(screen.getByLabelText(/downloaded zip, or the folder/)).toHaveValue(
        'C:\\picked\\models',
      ),
    )
    expect(chooseModels).toHaveBeenCalledWith('folder')

    chooseModels.mockResolvedValueOnce(null) // cancelled: the path stays
    await user.click(screen.getByRole('button', { name: 'Choose the zip…' }))
    expect(screen.getByLabelText(/downloaded zip, or the folder/)).toHaveValue('C:\\picked\\models')

    chooseModels.mockRejectedValueOnce(new Error('no dialog'))
    await user.click(screen.getByRole('button', { name: 'Choose the zip…' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The file dialog could not be opened',
    )
  })

  it('shows why a file was refused', async () => {
    const user = userEvent.setup()
    setup([
      {
        method: 'POST',
        path: `${MODELS}/install`,
        ...apiError('MODEL_SOURCE_INVALID', 'w600k_r50.onnx is not the selected model'),
      },
    ])

    await user.type(await screen.findByLabelText(/downloaded zip, or the folder/), 'C:\\x')
    await user.click(screen.getByRole('button', { name: 'Install the models' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'w600k_r50.onnx is not the selected model',
    )
  })

  it('offers Assisted first, shows exactly what each choice saves and saves the one chosen', async () => {
    const user = userEvent.setup()
    const { calls } = setup([{ method: 'PUT', path: MODE, respond: modeState('AUTOMATIC') }])

    expect(await screen.findByText(/You have not chosen yet/)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Assisted/ })).toBeChecked()
    expect(screen.getByText(/"match_threshold": 2/)).toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: /Automatic/ }))
    expect(screen.getByText(/"match_threshold": 0.45/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Use Automatic recognition' }))

    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
      mode: 'AUTOMATIC',
      shown_version: 'buffalo-l-verified-match-v1',
    })
    expect(await screen.findByText('Recognition mode saved: Automatic.')).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: /Assisted/ }))
    expect(screen.queryByText('Recognition mode saved: Automatic.')).not.toBeInTheDocument()
  })

  it('names the current choice, and reports a policy the owner made without offering to change it', async () => {
    setup([], true, 'ASSISTED')
    expect(await screen.findByText('Current choice: Assisted.')).toBeInTheDocument()
  })

  it('selects the saved Automatic mode when reopened and lets the user change it', async () => {
    const user = userEvent.setup()
    const { calls } = setup(
      [{ method: 'PUT', path: MODE, respond: modeState('ASSISTED') }],
      true,
      'AUTOMATIC',
    )

    expect(await screen.findByText('Current choice: Automatic.')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Automatic/ })).toBeChecked()
    expect(screen.getByRole('button', { name: 'Use Automatic recognition' })).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: /Assisted/ }))
    await user.click(screen.getByRole('button', { name: 'Use Assisted recognition' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
      mode: 'ASSISTED',
      shown_version: 'buffalo-l-abstain-only-v1',
    })
  })

  it('leaves an owner-made policy alone', async () => {
    setup([], true, 'CUSTOM')

    expect(await screen.findByText(/policy that this app did not write/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Use .* recognition/ })).toBeNull()
  })

  it('shows a refused choice', async () => {
    const user = userEvent.setup()
    setup([
      {
        method: 'PUT',
        path: MODE,
        ...apiError('POLICY_NOT_REPLACEABLE', 'A policy this app did not write is installed.', 409),
      },
    ])

    await user.click(await screen.findByRole('button', { name: 'Use Assisted recognition' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('did not write')
    expect(screen.queryByText(/Recognition mode saved/)).not.toBeInTheDocument()
  })

  it('reports the last provider and device without claiming current GPU use', async () => {
    setup([
      {
        path: '/readiness',
        respond: readiness({
          runtime_package: 'READY',
          processing_policy: 'UNAVAILABLE',
          execution_provider: 'DmlExecutionProvider',
          execution_device: 'NVIDIA GeForce RTX 4070',
          provider_fallback: 'NONE',
        }),
      },
    ])

    const found = (await screen.findByRole('heading', { name: '3. What the app found' })).closest(
      'section',
    )!
    await waitFor(() =>
      expect(within(found).getByText(/Face models: installed and registered/)).toBeInTheDocument(),
    )
    expect(within(found).getByText(/Recognition mode: not chosen yet/)).toBeInTheDocument()
    expect(
      within(found).getByText(/Last reported provider\(s\): DmlExecutionProvider/),
    ).toHaveTextContent('Reported device(s): NVIDIA GeForce RTX 4070')
    expect(within(found).getByText(/No fallback was reported/)).toBeInTheDocument()
    expect(within(found).getByText(/may be from different times/)).toHaveTextContent(
      'A reported adapter name may be inferred from selection settings rather than independently verified',
    )
    expect(within(found).getByText(/no in-app switch/)).toHaveTextContent('during a running job')
    expect(within(found).getByText(/no in-app switch/)).toHaveTextContent(
      'restarting the app does not add one',
    )
  })

  it('reports CPU without falsely calling it a graphics card or a fallback', async () => {
    setup([
      {
        path: '/readiness',
        respond: readiness({
          execution_provider: 'CPUExecutionProvider',
          execution_device: 'CPUExecutionProvider',
          provider_fallback: 'NONE',
        }),
      },
    ])

    expect(
      await screen.findByText(/Last reported provider\(s\): CPUExecutionProvider/),
    ).toBeInTheDocument()
    expect(screen.getByText(/No fallback was reported/)).toBeInTheDocument()
    expect(
      screen.getByText(/provider name may appear when the device is unknown/),
    ).toBeInTheDocument()
  })

  it('reports fallback and mixed providers without assuming which device was used', async () => {
    setup([
      {
        path: '/readiness',
        respond: readiness({
          execution_provider: 'CPUExecutionProvider,DmlExecutionProvider',
          execution_device: 'CPUExecutionProvider,Graphics adapter',
          provider_fallback: 'ACTIVE',
        }),
      },
    ])

    expect(await screen.findByText(/A fallback provider was used/)).toBeInTheDocument()
    expect(
      screen.getByText(/Last reported provider\(s\): CPUExecutionProvider,DmlExecutionProvider/),
    ).toHaveTextContent('Reported device(s): CPUExecutionProvider,Graphics adapter')
  })

  it('distinguishes a worker that has not started from missing telemetry', async () => {
    setup([{ path: '/readiness', respond: readiness({ execution_provider: 'NOT_STARTED' }) }])

    expect(await screen.findByText(/No model processing has been reported/)).toBeInTheDocument()
  })

  it('shows missing device and fallback telemetry as unavailable', async () => {
    setup([
      { path: '/readiness', respond: readiness({ execution_provider: 'CPUExecutionProvider' }) },
    ])

    expect(
      await screen.findByText(/Last reported provider\(s\): CPUExecutionProvider/),
    ).toHaveTextContent('Reported device(s): unavailable')
    expect(screen.getByText('Fallback status is unavailable.')).toBeInTheDocument()
  })

  it('says telemetry is unavailable if the backend omits it', async () => {
    setup()
    expect(
      await screen.findByText('Device information is unavailable from this backend.'),
    ).toBeInTheDocument()
  })

  it('reports a readiness error and allows a successful refresh', async () => {
    const user = userEvent.setup()
    let failed = true
    setup([
      {
        path: '/readiness',
        respond: () => {
          if (failed) throw new Error('offline')
          return readiness({
            execution_provider: 'CPUExecutionProvider',
            provider_fallback: 'NONE',
          })
        },
      },
    ])
    const error = await screen.findByText('Device information is unavailable. Try refreshing.')
    const status = error.closest('[role="status"]')
    expect(status).toHaveAttribute('aria-atomic', 'true')
    failed = false
    await user.click(screen.getByRole('button', { name: 'Refresh device information' }))
    const result = await screen.findByText(/Last reported provider\(s\): CPUExecutionProvider/)
    expect(result.closest('[role="status"]')).toBe(status)
  })
})
