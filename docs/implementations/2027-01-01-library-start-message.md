# A library that could not be opened at the start

- **Date:** 2027-01-01
- **Milestone:** the owner's daily-use list ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built and tried in the real window on a scratch library

The owner saw a message about a wrong library or folder when the app started. Which one could not be
established. What was found:

- **Opening the app again at once** met the one before, still closing: the shell lets a second window
  start before its backend has ended, and the library stayed locked for up to ten seconds. The start
  failed with `LibraryLockedError`. Opening now gives the lock 12 seconds (`LibraryLock(wait=…)`,
  chosen by the host; every other caller still fails at once).
- **The window named an exception** ("Reason: LibraryLockedError") and offered nothing to press. Each
  known cause now has its own words: open elsewhere, folder not found, made by a newer version, not a
  FaceIdentify library, another app profile. The window shows which folder it is about, with **Try
  again** (closes the app and starts it again: the shell's new `restart` command) and **Choose
  another library folder**. Any other cause still shows its name.

Nothing about what is refused has changed.

## Checks

- Backend: a library released after 0.3 s is opened; one that is held still fails at once without a
  wait. Window: every message, both buttons, and restarting after another folder is chosen.
- In the real window: a library released after 3 s opened after 4.8 s; one that stayed held was
  explained after 15 s, and **Try again** opened it once it was free, with one window left.

## Limits

- A library in use by another computer takes 12 seconds to be reported.
