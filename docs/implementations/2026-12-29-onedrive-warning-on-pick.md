# OneDrive warning when a folder is picked

- **Date:** 2026-12-29
- **Milestone:** M8 (daily-use plan, task C)
- **Status:** built and tested; not yet checked in the installed app

"Choose another folder" used to save the pick at once and warn only after the restart, because the
warning looked at the folder in use.

- **In the shell:** `choose_library` checks the folder it picked (`config::pick_library`, the same
  `in_onedrive` check, links followed, a folder not made yet accepted). A folder outside OneDrive is
  made and saved as before. One inside OneDrive is neither made nor saved: the shell keeps it in memory
  and returns `in_onedrive: true`. `use_picked_library` saves that held folder; the web view names the folder it
  showed only as a check, so a different pick is never saved in its place, and a failed save keeps the
  folder for another try. A new pick, or a cancelled dialog, drops it.
- **In the web view:** Setup (and the "different app profile" screen, which uses the same command) says
  the folder is in OneDrive and offers "Pick a different folder" or "Use it anyway".

**Limits:** the shell holds one waiting folder; leaving the screen with the question open leaves the
setting and the disk as they were.

**Follow-up (edge cases found after the first merge):**

- A OneDrive folder that is itself a link counts: `in_onedrive` compares with each root as written and
  where it really is, so picking the real folder is warned about (and a new default library avoids it).
- "Use it anyway" and the pickers take one click at a time; the buttons are unavailable meanwhile.
  The shell refuses a second choice while one runs (`config::OneAtATime`) and makes the folder off the
  async threads.
- When the warning closes the keyboard returns to the button that opens the picker, and the warning
  says "This folder is not saved yet", which stays true after an earlier folder was saved.

