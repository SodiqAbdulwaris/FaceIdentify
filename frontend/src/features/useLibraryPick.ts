import { useState } from 'react'
import { chooseLibrary, keepPickedLibrary } from '@/native/backend'

/**
 * Choosing the library folder. A folder outside OneDrive is saved by the shell at once. One inside
 * it is not: `waiting` holds it until the person picks another folder or says to use it anyway.
 */
export function useLibraryPick() {
  const [saved, setSaved] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  async function choose() {
    setFailed(false)
    setWaiting(null)
    try {
      const picked = await chooseLibrary()
      if (picked === null) return
      if (picked.in_onedrive) setWaiting(picked.library_root)
      else setSaved(picked.library_root)
    } catch {
      setFailed(true)
    }
  }

  async function keepAnyway() {
    setFailed(false)
    try {
      setSaved(await keepPickedLibrary())
      setWaiting(null)
    } catch {
      setFailed(true)
    }
  }

  return { saved, waiting, failed, choose, keepAnyway }
}
