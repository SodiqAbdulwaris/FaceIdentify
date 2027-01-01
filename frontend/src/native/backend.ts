// The bridge to the desktop shell: where the backend is and what only the shell can do.
//
// The shell starts the backend and owns the per-launch token; the web view asks it (never the
// network) for the connection. In a plain browser (`npm run dev`) there is no shell, so a backend
// started by hand can be named with VITE_BACKEND_URL and VITE_BACKEND_TOKEN for development.

import { invoke } from '@tauri-apps/api/core'

export interface Connection {
  base_url: string
  events_url: string
  token: string
  protocol: string
}

export type BackendStatus =
  | { state: 'starting' }
  | { state: 'ready'; connection: Connection }
  | { state: 'failed'; error: string }
  /** The folder the user chose is not there; no new library was made in its place. */
  | { state: 'library_missing' }

export const NO_SHELL_MESSAGE =
  'FaceIdentify has to be opened through the desktop app. For browser development, set ' +
  'VITE_BACKEND_URL and VITE_BACKEND_TOKEN to a backend started by hand.'

export function inShell(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
}

export async function backendStatus(): Promise<BackendStatus> {
  if (inShell()) return invoke<BackendStatus>('backend_status')
  const base = import.meta.env.VITE_BACKEND_URL as string | undefined
  const token = import.meta.env.VITE_BACKEND_TOKEN as string | undefined
  if (!base || !token) return { state: 'failed', error: NO_SHELL_MESSAGE }
  return {
    state: 'ready',
    connection: {
      base_url: base,
      events_url: `${base.replace(/^http/, 'ws')}/api/v1/events`,
      token,
      protocol: 'faceidentify.v1',
    },
  }
}

/** The image files the user picks in the native dialog (empty if they cancel or there is no shell). */
export async function chooseImages(): Promise<string[]> {
  return inShell() ? invoke<string[]>('choose_images') : []
}

export interface FolderChoice {
  folder: string
  /** Full paths of the pictures and videos in it and its subfolders. */
  files: string[]
  videos: number
  bytes: number
  /** Pictures of a kind that cannot be imported (HEIC, GIF, TIFF). */
  unsupported: number
  /** Subfolders that could not be read. */
  unreadable: number
}

/** The folder the user picks to import, and what it holds (null if they cancel). Nothing is read. */
export async function chooseFolder(): Promise<FolderChoice | null> {
  return inShell() ? invoke<FolderChoice | null>('choose_folder') : null
}

/** The one picture the user picks in the native dialog to search with (null if they cancel). */
export async function choosePicture(): Promise<string | null> {
  return inShell() ? invoke<string | null>('choose_picture') : null
}

/** The face models the user obtained: a zip or a folder picked in the native dialog (null if they cancel). */
export async function chooseModels(kind: 'zip' | 'folder'): Promise<string | null> {
  return inShell() ? invoke<string | null>('choose_models', { kind }) : null
}

/** A folder of the user's to copy photos to (null if they cancel): the same plain folder dialog. */
export const chooseExportFolder = () => chooseModels('folder')

export interface LibraryChoice {
  library_root: string
  /** OneDrive would upload it: the shell has saved nothing and waits for `keepPickedLibrary`. */
  in_onedrive: boolean
}

/** The folder the user picks to keep the library in (saved by the shell, used after a restart). */
export async function chooseLibrary(): Promise<LibraryChoice | null> {
  return inShell() ? invoke<LibraryChoice | null>('choose_library') : null
}

/** Save the folder in OneDrive that the shell is holding, once the user chose to use it anyway.
 * `folder` is the one the user was shown; the shell saves what it holds, and only if it is that. */
export async function keepPickedLibrary(folder: string): Promise<string> {
  if (!inShell()) throw new Error(NO_SHELL_MESSAGE)
  return invoke<string>('use_picked_library', { folder })
}

/** Close the app and start it again (nothing happens outside the shell). */
export async function restartApp(): Promise<void> {
  if (inShell()) await invoke('restart')
}

/** Where the library is kept (empty outside the shell). */
export async function libraryRoot(): Promise<string> {
  if (!inShell()) return ''
  const info = await invoke<{ library_root: string }>('library_info')
  return info.library_root
}

/** Whether the library's folder is one that OneDrive uploads (false outside the shell). */
export async function libraryInOneDrive(): Promise<boolean> {
  if (!inShell()) return false
  return (await invoke<{ in_onedrive: boolean }>('library_info')).in_onedrive
}

/** Whether FACEIDENTIFY_LIBRARY_ROOT names the folder, which wins over a choice made in the app. */
export async function librarySetByEnvironment(): Promise<boolean> {
  if (!inShell()) return false
  return (await invoke<{ set_by_environment: boolean }>('library_info')).set_by_environment
}
