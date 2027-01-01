import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  NO_SHELL_MESSAGE,
  backendStatus,
  chooseFolder,
  chooseImages,
  chooseLibrary,
  keepPickedLibrary,
  libraryInOneDrive,
  librarySetByEnvironment,
  chooseModels,
  choosePicture,
  inShell,
  libraryRoot,
} from './backend'

const invoke = vi.hoisted(() => vi.fn())
vi.mock('@tauri-apps/api/core', () => ({ invoke }))

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  invoke.mockReset()
})

describe('outside the desktop shell', () => {
  it('has no shell, no files to pick and no library folder', async () => {
    expect(inShell()).toBe(false)
    expect(await chooseImages()).toEqual([])
    expect(await chooseFolder()).toBeNull()
    expect(await choosePicture()).toBeNull()
    expect(await chooseModels('folder')).toBeNull()
    expect(await chooseLibrary()).toBeNull()
    await expect(keepPickedLibrary('C:\\x')).rejects.toThrow(NO_SHELL_MESSAGE)
    expect(await librarySetByEnvironment()).toBe(false)
    expect(await libraryInOneDrive()).toBe(false)
    expect(await libraryRoot()).toBe('')
  })

  it('fails with an explanation when no backend was named for development', async () => {
    vi.stubEnv('VITE_BACKEND_URL', '')
    vi.stubEnv('VITE_BACKEND_TOKEN', '')

    expect(await backendStatus()).toEqual({ state: 'failed', error: NO_SHELL_MESSAGE })
  })

  it('needs both the address and the token of a backend started by hand', async () => {
    vi.stubEnv('VITE_BACKEND_URL', 'http://127.0.0.1:8000')
    vi.stubEnv('VITE_BACKEND_TOKEN', '')
    expect(await backendStatus()).toEqual({ state: 'failed', error: NO_SHELL_MESSAGE })

    vi.stubEnv('VITE_BACKEND_URL', '')
    vi.stubEnv('VITE_BACKEND_TOKEN', 'dev-token')
    expect(await backendStatus()).toEqual({ state: 'failed', error: NO_SHELL_MESSAGE })
  })

  it('connects to a backend started by hand when it is named', async () => {
    vi.stubEnv('VITE_BACKEND_URL', 'http://127.0.0.1:8000')
    vi.stubEnv('VITE_BACKEND_TOKEN', 'dev-token')

    expect(await backendStatus()).toEqual({
      state: 'ready',
      connection: {
        base_url: 'http://127.0.0.1:8000',
        events_url: 'ws://127.0.0.1:8000/api/v1/events',
        token: 'dev-token',
        protocol: 'faceidentify.v1',
      },
    })
  })
})

describe('inside the desktop shell', () => {
  it('asks the shell, never the network, for the backend, the files and the library', async () => {
    vi.stubGlobal('__TAURI_INTERNALS__', {})
    ;(window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {}
    invoke.mockImplementation(async (command: string) => {
      if (command === 'backend_status') return { state: 'starting' }
      if (command === 'choose_images') return ['C:\\pictures\\a.png']
      if (command === 'choose_models') return 'C:\\downloads\\buffalo_l.zip'
      if (command === 'library_info') return { library_root: 'C:\\FaceIdentify\\library', in_onedrive: true }
      throw new Error(`unexpected command ${command}`)
    })

    try {
      expect(inShell()).toBe(true)
      expect(await backendStatus()).toEqual({ state: 'starting' })
      expect(await chooseImages()).toEqual(['C:\\pictures\\a.png'])
      expect(await chooseModels('zip')).toBe('C:\\downloads\\buffalo_l.zip')
      expect(invoke).toHaveBeenCalledWith('choose_models', { kind: 'zip' })
      const folder = { folder: 'C:\\p', files: [], videos: 0, bytes: 0, unsupported: 0, unreadable: 0 }
      invoke.mockResolvedValueOnce(folder)
      expect(await chooseFolder()).toEqual(folder)
      const choice = { library_root: 'C:\\OneDrive\\FaceIdentify', in_onedrive: true }
      invoke.mockResolvedValueOnce(choice)
      expect(await chooseLibrary()).toEqual(choice)
      invoke.mockResolvedValueOnce(choice.library_root)
      expect(await keepPickedLibrary(choice.library_root)).toBe(choice.library_root)
      expect(invoke).toHaveBeenCalledWith('use_picked_library', { folder: choice.library_root })
      expect(await libraryRoot()).toBe('C:\\FaceIdentify\\library')
      expect(await libraryInOneDrive()).toBe(true)
      invoke.mockResolvedValueOnce({ set_by_environment: true })
      expect(await librarySetByEnvironment()).toBe(true)
      invoke.mockResolvedValueOnce({ library_root: 'C:\\FaceIdentify', in_onedrive: false })
      expect(await libraryInOneDrive()).toBe(false)
    } finally {
      delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__
    }
  })
})
