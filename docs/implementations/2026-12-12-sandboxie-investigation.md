# Sandboxie isolated payload investigation

- **Date:** 2026-12-12
- **Status:** partial; installer lifecycle and download-progress behavior still need verification.

## What was checked

At the owner's request Sandboxie Plus 1.19.1 was installed and a dedicated box was configured with
its storage on the external drive. Specific default library and application-state paths were configured as blocked; the actual live roots
and path aliases were not independently verified. A synthetic host marker remained unchanged when a boxed process modified its sandbox copy;
a new marker appeared only in sandbox storage. A separate synthetic protected-file read was denied.
These checks establish those specific behaviors, not comprehensive filesystem or security isolation.

The silent FaceIdentify installer exited with code 2 and did not install the application. The cause
was not established. The generated installer checks for running instances; the owner's normal app
was running, so the installer was not retried. The owner's existing app remained running.

The previously built candidate installer (the recognition-mode CORS and confirmation candidate,
before later Setup navigation and model-download progress changes) was extracted into box storage.
Its backend imported the supported models from an existing local directory into a new boxed scratch
library, completed synthetic-image processing, and generated face representations from locally
available test images using DirectML on an NVIDIA RTX 4070 Laptop GPU and forced CPU, both without
reported fallback. The extracted desktop shell and backend processes started in the box; the shell
was responsive and the backend returned an authentication challenge on loopback. Initially no app
window appeared; after directing WebView2 data to a separate boxed scratch directory while retaining
the default app-data block, the owner-authorized computer-use check observed the library page render
with live updates. The installer workflow and later merged UI changes were not established by this first check.

A later installer built from merged main `4f5f02639027ec32300d31cc1ea5564abb76663d` had SHA-256
`381231d8ce0eec323d659ee0f8fb1f802ee831628f424520e4602d5c90675c59`. Its extracted shell rendered
the scratch library in the box. An owner-authorized computer-use check opened Setup from the main
navigation, confirmed Assisted was selected, and observed the save confirmation. Its extracted
backend imported models into a second scratch library, processed a synthetic image, and generated
face representations from local test images on DirectML (RTX 4070) and CPU with no reported
fallback. This is extracted-payload evidence; the sandboxed installer did not pass.

No photographs, model weights, biometric results, indexes or databases were sent or committed.
The check is functional inference evidence, not calibration or recognition accuracy evidence.
The user's Windows VM recovery attempt remained running separately.

## Open work

Independently review the record, run applicable exact-head CI, retest the actual installer without
endangering a running host instance, and verify model-download progress in the installed shell. Confirm
the actual isolated runtime paths and real installation/update/uninstall behavior before claiming a
clean Windows lifecycle test. Windows VM GPU support remains unverified.
