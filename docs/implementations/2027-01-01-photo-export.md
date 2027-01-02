# Copy photos out of the library

- **Date:** 2027-01-01
- **Milestone:** the owner's daily-use list ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built; tested with synthetic files and in the real window on a scratch library

## What changed

- **Copy these photos to a folder** on a person's page copies every photo the person appears in to a
  folder picked in the system's dialog. The button counts along ("Copying 3 of 40…"), Stop ends it
  after the photo in hand, and a line says what was copied, what was there already and which could
  not be copied. Leaving the page also stops it, so the line asks to stay until it is done. Photos in the recycle bin are left out. Videos are left out and counted, because
  they can be very large.
- **Copy to a folder** on the page of a photo or a video copies that one.
- `POST /sources/{id}/export` copies one original (`export_source.py`); the window asks for each in
  turn, as an import does.

## What is safe about it

- **A file that is there is never replaced.** The copy is written under a name of its own and then
  renamed, which fails on Windows when the name is taken. The next free name is used: `a (2).jpg`.
- A file that already holds the same bytes under one of those names is left as it is, so doing it
  again adds only what is new.
- The copy is the original's exact bytes, checked against the hash recorded at import. One that
  does not match is not kept. When the disk fills up, nothing half-written stays behind.
- A folder inside the library or the app's own storage is refused, however its path is written. The library is not changed.

The owner chose this practical safety on 2026-12-29 (decision 3 of the plan), in place of the
retained folder handles [the earlier plan](../plans/FOLDER_BACKFILL_REMEDIATION.md) asked for. The
blocked route `/photo-export` was not used: it stays blocked.

## Limits

- The copies carry the information the camera stored in them, such as the place. Names given in
  FaceIdentify are not written into them.
- The copy's file date is today's.
- A person with more than one remembered face has a page, and a button, for each.
- If the computer stops in the middle of a copy, a file named `.faceidentify-….part` can stay in the
  folder. It can be deleted.
