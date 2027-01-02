# Import a whole folder

- **Date:** 2027-01-01
- **Milestone:** the owner's daily-use list ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built; tested with synthetic files and in the real window on a scratch library

## What changed

- **Import a folder** in the Library opens the system's folder picker. The window then says how many
  photos and videos the folder and its subfolders hold and how much space the copies may take, and
  imports nothing until the person agrees. The files then go through the same import as files picked
  by hand, one by one: photos start by themselves, videos wait for Process, Stop works.
- The desktop shell lists the folder (`choose_folder`, `config::media_in`): names and sizes only.
  It leaves alone links and junctions, hidden and system entries, and any folder that is a
  FaceIdentify library. It counts pictures of a kind that cannot be read (HEIC, GIF, TIFF) and
  subfolders it may not open, and the window says so.
- **A folder can be imported again.** What the library or its recycle bin already has, byte for byte,
  is left out and counted (`skip_existing`, `409 SOURCE_ALREADY_IMPORTED`). A video is only hashed
  when the library has a file of exactly its size. Files picked by hand are still always imported.

## The safety it has, and has not

The owner chose practical safety on 2026-12-29 (decision 3 of the plan), in place of the retained
folder handles [the earlier plan](../plans/FOLDER_BACKFILL_REMEDIATION.md) asked for. Links are
checked when the folder is listed. A program on the same computer that swaps a folder for a link
between the question and the import could still have another file copied into the library, where the
person would see it. The
blocked routes `/folders/scan` and `/folders/import` were not used: they stay blocked.

## Limits

- The list of files is made once. Files added to the folder after the question are not imported.
- Two different files of the same photograph (resized, or sent through a chat app) are two pictures.
- HEIC photos are counted, not imported.
