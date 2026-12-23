# The library stays out of OneDrive

- **Date:** 2026-12-23
- **Milestone:** M8 (changes decision R8; the owner asked for it on 2026-12-23)
- **Status:** built and tested; not yet checked in the installed app

R8 put the default library in `Documents\FaceIdentify`. Windows often moves Documents into OneDrive,
as on the owner's computer, and then pictures and face data may be uploaded, which the product
promises not to do.

- **New libraries:** when Documents is inside OneDrive, the default is `FaceIdentify` in the user's
  own folder (`C:\Users\<name>\FaceIdentify`). It is still visible, and no uninstaller option reaches
  it. Otherwise Documents is used as before.
- **Existing libraries** are used where they are and never moved. The Library and Setup pages warn if
  the folder in use is in OneDrive, whoever chose it.
- **How it is recognised:** the folder is under one of `OneDrive`, `OneDriveConsumer` or
  `OneDriveCommercial`, or under a folder named `OneDrive` or `OneDrive - <organisation>`.

**Limits:** other sync programs (Dropbox, Google Drive) and a folder that only links into OneDrive are
not recognised. Changing the folder does not move the library or remove what was already uploaded.
