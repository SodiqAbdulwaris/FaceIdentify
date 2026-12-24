# Cameras follow the user, and a library gets its own folder

- **Date:** 2026-12-24
- **Milestone:** M7 and M8 (the owner asked for it on 2026-12-24, after using the installed app)
- **Status:** built and tested; not yet checked in the installed app

- **Library folder:** choosing a folder puts the library in a `FaceIdentify` folder inside it, not
  loose among the user's files (`config::library_in`). A folder that already holds a library is opened
  as it is, and so is an empty folder already named `FaceIdentify`. Nothing is moved. A folder that
  takes no files is refused when it is chosen, and the OneDrive warning follows links.
- **Cameras in every library:** a camera belongs to one library, so another library folder started with
  none. Their names and devices are now also in `cameras.json` in the local state root, and a library
  that is opened gets those it lacks (`CameraService.carry_over`). The open
  library's own cameras join the list. A removed camera leaves it for good, unless it is added again; a
  library that already has it keeps it.
  History never leaves its library, and no camera starts on its own (M7 decision C4 stands).
- **A camera that is not there:** the Cameras page compares the cameras with the devices the computer
  offers. A missing one says "Not connected" and cannot be started or searched with; the page looks
  again every 5 seconds while it is open. If the devices cannot be listed, nothing is called
  missing. A camera in use by another program is still reported when it is started, and one that Windows
  lists but does not open says so (`CAMERA_CANNOT_OPEN`).

**Limits:** Windows may give a USB camera another path in another port. It then shows as not
connected and has to be added again.
