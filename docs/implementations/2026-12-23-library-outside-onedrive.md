# The library stays out of OneDrive

- **Date:** 2026-12-23
- **Milestone:** M8 (changes decision R8; the owner asked for it on 2026-12-23)
- **Status:** built and tested; not yet checked in the installed app

R8 put the default library in `Documents\FaceIdentify`. Windows often moves Documents into OneDrive,
as on the owner's computer, and then pictures and face data may be uploaded, which the product
promises not to do.

- **New libraries:** when Documents is inside OneDrive, the default is `FaceIdentify` in the user's
  own folder (`C:\Users\<name>\FaceIdentify`). It is still visible, and no uninstaller option reaches
  it. Otherwise Documents is used as before. If the user's folder cannot be found, the application's
  data folder is used, never OneDrive.
- **Existing libraries** are used where they are and never moved. The application notes
  which default library it opened (`last-default-library.json`, beside `shell.json`) and opens it
  again while it is there, because Documents can move into OneDrive and back. Without a note, the
  older default places come first, as in earlier versions. The Library and Setup pages warn if
  the folder in use is in OneDrive, whoever chose it.
- **How it is recognised:** the folder is under one of `OneDrive`, `OneDriveConsumer` or
  `OneDriveCommercial`, or under a folder named `OneDrive` or `OneDrive - <organisation>`,
  even one that no longer syncs: a warning too many is better than one too few.

**Limits:** other sync programs (Dropbox, Google Drive) and a folder that only links into OneDrive are
not recognised. Changing the folder does not move the library or remove what was already uploaded.
