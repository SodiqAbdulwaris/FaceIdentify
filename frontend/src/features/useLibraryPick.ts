import { useEffect, useRef, useState } from 'react'
import { chooseLibrary, keepPickedLibrary } from '@/native/backend'

/**
 * Choosing the library folder. A folder outside OneDrive is saved by the shell at once. One inside
 * it is not: `waiting` holds it until the person picks another folder or says to use it anyway.
 * Only one pick or confirmation runs at a time (`busy` disables the buttons meanwhile), and when the
 * question closes the keyboard goes back to `opener`, the button that opens the picker.
 */
export function useLibraryPick() {
  const [saved, setSaved] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  const running = useRef(false) // (a second click can come before the buttons are disabled)
  const refocus = useRef(false)
  const opener = useRef<HTMLButtonElement>(null)

  // A disabled button cannot take focus, so it waits until the work is over and it is enabled again.
  useEffect(() => {
    if (!busy && refocus.current) {
      refocus.current = false
      opener.current?.focus()
    }
  }, [busy])

  async function once(work: () => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(true)
    setFailed(false)
    refocus.current = waiting !== null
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
      setWaiting(null)
      const picked = await chooseLibrary()
      if (picked === null) return
      if (picked.in_onedrive) setWaiting(picked.library_root)
      else setSaved(picked.library_root)
    })

  const keepAnyway = () =>
    once(async () => {
      if (waiting === null) return
      setSaved(await keepPickedLibrary(waiting))
      setWaiting(null)
    })

  return { saved, waiting, failed, busy, opener, choose, keepAnyway }
}
