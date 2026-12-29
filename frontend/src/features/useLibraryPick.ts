import { useEffect, useRef, useState, type RefObject } from 'react'
import { chooseLibrary, keepPickedLibrary } from '@/native/backend'

/**
 * Choosing the library folder. A folder outside OneDrive is saved by the shell at once. One inside
 * it is not: `waiting` holds it until the person picks another folder or says to use it anyway.
 * Only one pick or confirmation runs at a time (`busy` disables the buttons meanwhile), and when the
 * question closes the keyboard goes back to `opener`, the button that opens the picker; when saving
 * fails and the question stays, it goes back to `retry`, "Use it anyway".
 */
export function useLibraryPick() {
  const [saved, setSaved] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  const running = useRef(false) // (a second click can come before the buttons are disabled)
  const refocus = useRef<RefObject<HTMLButtonElement | null> | null>(null)
  const opener = useRef<HTMLButtonElement>(null)
  const retry = useRef<HTMLButtonElement>(null)

  // A disabled button cannot take focus, so it waits until the work is over and it is enabled again.
  useEffect(() => {
    if (!busy && refocus.current) {
      refocus.current.current?.focus()
      refocus.current = null
    }
  }, [busy])

  async function once(work: () => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(true)
    setFailed(false)
    try {
      await work()
    } catch {
      setFailed(true)
    } finally {
      running.current = false
      setBusy(false)
    }
  }

  const choose = () =>
    once(async () => {
      if (waiting !== null) refocus.current = opener
      setWaiting(null)
      const picked = await chooseLibrary()
      if (picked === null) return
      if (picked.in_onedrive) setWaiting(picked.library_root)
      else setSaved(picked.library_root)
    })

  const keepAnyway = () =>
    once(async () => {
      if (waiting === null) return
      try {
        setSaved(await keepPickedLibrary(waiting))
        setWaiting(null)
        refocus.current = opener
      } catch (error) {
        refocus.current = retry
        throw error
      }
    })

  return { saved, waiting, failed, busy, opener, retry, choose, keepAnyway }
}
