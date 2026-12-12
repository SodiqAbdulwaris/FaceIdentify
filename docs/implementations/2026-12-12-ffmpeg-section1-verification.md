# FFmpeg and installer verification after PR #299

- **Date:** 2026-12-12
- **Status:** section 1 in progress; no handoff yet.
- **Merged source:** `1416f32f65ed9aa0d83966561540f94fb80d278a`.

PR #299 merged after an independent read-only review, fixes for malformed pointers, staging
sharing violations and duplicate ZIP entries, and an independent follow-up review with no material
findings. All exact-head CI checks passed, including Windows backend tests with 100% branch coverage
and the synthetic installer job. System-tool opt-in remains deferred.

A release NSIS installer built from merged main locally. Its SHA-256 is
`35d073ca51d1ba8fcd0425aa9c6c8f0580f09ad1460ca24df0ffeb33d79ff191`.
The preceding reviewed-source staged check passed synthetic image processing and video frame
decoding. This does not establish real-model behavior in an installed shell.

The merged build's staged frozen backend used a new scratch library and local state. The supported
models were imported through the production offline-install endpoint. Real-model processing of a
synthetic image completed on DirectML and CPU, and processing locally available test images produced
face representations on each provider without reported fallback. Images, weights, biometric results
and scratch database remain local. This is a functional inference check, not an accuracy or
calibration measurement; recognition remains uncalibrated.

The isolated-profile NSIS install, upgrade, uninstall and data-retention checks remain open. After
the owner explicitly accepted the non-commercial research terms for a scratch-only test, the staged
merged backend downloaded, verified and installed the supported models through the production
download endpoint into a separate scratch library and state. The result remained local. This
verifies the staged backend, not the installed shell. The FFmpeg linked-library licence and release
distribution review also remain open. The pre-rebase backup stash and worktrees with ignored files
are retained.

One local staged generation, including its manifest, measured 155,529,489 bytes (about 148 MiB). Five generations existed in the build scratch state after repeated builds; they were retained. At measurement, the system drive reported 16,370,692,096 bytes free. Annual retained growth is approximately 155,529,489 bytes multiplied by the number of new generations per year. An update rate is not established; repeated test builds do not measure the production rate. No reclamation or quota is claimed.

The owner asked whether a VM could replace a separate Windows profile. The existing installer CI runs on an isolated Windows runner. A proposed extension creates a synthetic SQLite library and local-state marker there, exercises the same-version in-place updater path, then checks both after update and uninstall. Only generated data is used; no database or model weights are uploaded. The helper checks passed locally. The isolated Windows installer job passed the synthetic update,
post-update smoke, uninstall and data-retention steps; all exact-head CI checks remain merge gates. This will not establish an upgrade between different versions, installed real-model inference, or GPU behavior on the owner's machine.

The proposed VM check places its synthetic SQLite fixture at the library's normal database path and repeats the installed-backend synthetic smoke check after the in-place update. The isolated Windows installer job passed these checks; its synthetic fixture is not a real library.

An independent review found that the first VM test draft used a custom library location and did not demonstrate that the updater restored installed files. The revised workflow uses the disposable runner's default Documents library path and removes a generated bundled licence file before update, then requires it to be restored. The revised code requires independent follow-up review and exact-head CI before merge.

A follow-up proposes building the earlier packaged-installer revision and the candidate on the same disposable Windows runner, then installing the earlier build and updating to the candidate. Both declare version 0.1.0, so this tests an update between different source revisions through the updater path, not a semantic-version upgrade. The test compares the installed executable with the candidate build and keeps the synthetic SQLite and state checks. The earlier installer and synthetic database remain on the runner and are not uploaded. Independent review and exact-head CI must establish whether this works.

An independent review found that sharing build output and checking only the Tauri executable could permit stale backend output to pass. The revised workflow checks out the earlier revision separately, records its frozen-backend hash, requires the installed baseline to match it, and requires the updated backend to match a different candidate hash. The two builds remain on the isolated runner. This revision needs fresh review and exact-head CI.

The first isolated two-checkout CI attempt built the earlier installer, but the candidate build selected the nested earlier Tauri project and failed; no upgrade ran. The workflow now names the candidate Tauri and frontend paths explicitly and skips uninstall when the installed path was not recorded, including failures during installation or baseline verification. The runner is disposable. The changed workflow needs fresh review and exact-head CI.

The next VM attempt built both revisions and installed the earlier one, but the shell hash check failed: it compared the installed executable with the standalone build output. Local read-only inspection of a generated installer with 7-Zip showed that its packaged shell differs from that standalone output, while its packaged frozen backend matched its build output. The workflow now extracts the candidate shell from the installer and compares against that exact payload; the separate baseline and candidate backend checks remain. The revised test requires fresh review and exact-head CI.

The isolated Windows installer job subsequently passed with two separately built source revisions: the earlier backend matched its recorded hash, the updated shell matched the candidate installer payload, and the installed backend matched the distinct candidate build. The synthetic installed-backend smoke, SQLite fixture and state marker checks passed after update, and the fixture and marker survived uninstall. Both builds report version 0.1.0; this does not verify a version-number upgrade, real-library migration or installed real-model/GPU inference. All exact-head CI and independent review remain merge gates.

A follow-up proposes probing a generated video with the installed bundled FFmpeg while program-specific outbound firewall rules are enabled for the frozen backend, ffmpeg and ffprobe on the disposable GitHub-hosted Windows runner. It checks the reported executable path and decoded frames and removes only its own firewall rules afterward. It refuses to run this firewall check on a self-hosted runner and requires enabled firewall profiles. The check is unverified until independently reviewed and run in CI; it is not a test of the owner's physical network or installed shell.

Independent review found that enabled firewall profiles alone do not establish effective program blocking. The previous proposed test checked active profiles and application rules using a local TCP positive/negative/positive control with a separately blocked executable. This is a control of equivalent rule enforcement, not a direct negative test of every application executable; it cannot prove that no connection was attempted or cover unlisted child processes. Independent follow-up review and exact-head CI are required.

The first VM run of the revised firewall control failed before it created the first rule because Windows requires a DisplayName. The positive local TCP control had connected; no firewall enforcement or bundled offline probe was established by that run. The rule creation now supplies the required name and needs fresh review and CI.

The follow-up reviewer noted that a pre-existing firewall rule with a generated name could otherwise be removed if creation failed. The test now refuses existing names and tracks successfully created rules for cleanup. This remains an isolated-runner test and needs fresh review and CI.

The next hosted-runner attempt created the rules, but its negative control still connected to the runner's own non-loopback address; the test failed closed and did not establish offline behavior. The proposed control now makes only a HEAD request to the already-approved public FFmpeg source before, during and after the equivalent program block. It runs only on manual workflow dispatch, not per-commit CI, and sends no private data. A local positive HEAD control passed; firewall enforcement and the bundled probe still require independent review and a manual Windows-runner result.

An earlier candidate passed the active-policy checks on a [manual hosted Windows runner](https://github.com/SodiqAbdulwaris/FaceIdentify/actions/runs/48965379917), approved-source HEAD positive/block/positive control, and installed bundled-video probe with the named application rules active. It decoded synthetic frames using the bundled FFmpeg and retained the synthetic data after uninstall. This demonstrates the scoped operation did not require a successful outbound connection under those rules; it does not prove zero attempted connections, directly test every named executable's network behavior, or cover unlisted children. The manual result and all exact-head PR checks remain merge gates.

## Extracted installer payload and local real-model check

The locally built NSIS installer identified above was extracted into a new scratch directory. The
extracted frozen backend imported the supported models through the offline-install endpoint into a
new scratch library, completed synthetic image processing, and produced face representations from
local test images on DirectML (RTX 4070) and CPU without reported fallback. The installer hash
matched the recorded build; product source files were unchanged between that build and current main,
though later verification tooling changed. Images, models, scratch databases and results stayed
local. In a second scratch library, the extracted backend also downloaded and verified the supported
models after the owner accepted their research terms. This exercises the packaged backend payload,
not NSIS installation, the desktop shell, recognition accuracy, or a version-number upgrade.

PR #308 subsequently merged after independent review and all exact-head checks; its separate
[manual installer run](https://github.com/SodiqAbdulwaris/FaceIdentify/actions/runs/48966982759)
passed the same scoped synthetic video and data-retention checks on the final head.

## Installed-profile setup observation

The owner installed and opened the application in two Windows accounts, including the separate
S.A test profile. A locally inspected setup screenshot showed the model download pending and a
separate backend-reachability error below the recognition setting. The owner later reported that
the download had not completed. A later locally inspected screenshot of the test profile reported that the face models are installed. Another screenshot showed an empty `Documents/FaceIdentify/models` folder; that is not the default runtime package location and does not establish the download temporary state.
A later setup screenshot showed the test library inside the S.A Documents profile. The owner reported
the backend-reachability error persisted and Assisted did not work; the backend rejects the mode
request preflight because `PUT` is absent from the CORS method list. The owner reported a separate LibraryLockedError
cleared after closing the other instance and reopening the app. The CORS fix and installed
retest remain pending. The owner requested
visible download progress as later work; see the continuation sections. The
screenshot and all model files remain local.
