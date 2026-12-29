import { useRef, useState } from 'react'
import { chooseLibrary, keepPickedLibrary } from '@/native/backend'

/**
 * Choosing the library folder. A folder outside OneDrive is saved by the shell at once. One inside
 * it is not: `waiting` holds it until the person picks another folder or says to use it anyway.
 */
export function useLibraryPick() {
  const [saved, setSaved] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  const picking = useRef(false) // (one dialog at a time: the shell holds one waiting folder)

  async function choose() {
    if (picking.current) return
    picking.current = true
    setFailed(false)
    setWaiting(null)
    try {
      const picked = await chooseLibrary()
      if (picked === null) return
      if (picked.in_onedrive) setWaiting(picked.library_root)
      else setSaved(picked.library_root)
    } catch {
      setFailed(true)
    } finally {
      picking.current = false
    }
  }

  async function keepAnyway() {
    if (waiting === null) return
    setFailed(false)
    try {
      setSaved(await keepPickedLibrary(waiting))
      setWaiting(null)
    } catch {
      setFailed(true)
    }
  }

  return { saved, waiting, failed, choose, keepAnyway }
}
