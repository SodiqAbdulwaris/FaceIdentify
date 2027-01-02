# Licences and commercialisation record

**Status:** started 2026-10-07 at the owner's request. **Use today:** FaceIdentify is **personal and
local only** (owner decision 2026-10-07): it is not sold, bundled or distributed. This file records
every third-party thing whose terms would matter if that ever changes, so a decision to commercialise
starts from a list instead of an archaeology project. It is **not legal advice**, and anything marked
*not verified* has not been read at source.

Keep it true: whoever adds a dependency, a model, a dataset, a font, an icon set or a build tool adds
a row here in the same change.

## 1. What would block a commercial release today

| # | Blocker | Why | What would unblock it |
|---|---|---|---|
| 1 | **The face models** (`buffalo_l`: SCRFD-10GF and ArcFace ResNet50) | InsightFace states that all its pretrained models are "available for non-commercial research purposes only"; the code is MIT, the weights are not. Using them in a personal app is the owner's accepted risk (section 2), not a verified permission. | A commercial licence from InsightFace for these weights, or different weights whose licence and **training-data terms** permit commercial use (section 2.3). A change of model is a new representation space and a re-run of R2 to R4 in `docs/plans/M5_PLAN.md`. |
| 2 | **No licence for our own code** | The repository has no `LICENSE` file, so no licence grants anyone else rights to the code: by default all rights stay with the rightsholder(s), who may still grant permission by contract. | The owner chooses a licence (or keeps it proprietary) and adds the file. See section 3. |
| 3 | **Biometric-privacy law** | Face recognition of identifiable people is regulated separately from copyright (section 9). | Legal review per market, consent flows, retention and deletion. |
| 4 | **NVIDIA runtime libraries** | The GPU path uses NVIDIA's CUDA and cuDNN runtime libraries, which are proprietary and have their own redistribution terms (section 4). | Read the current NVIDIA licence for every file that would be shipped; or ship the CPU path only. |
| 4b | **Microsoft DirectML** (since 2026-10-15) | The shipped Windows build bundles `DirectML.dll` under Microsoft's proprietary DirectML terms (section 4). They permit distribution inside an application for Windows (read 2026-10-15). | Ship the terms with the installer and keep Microsoft's notices; confirm the wheel's copy is covered (section 4). |
| 5 | **Unverified Rust crates and the build tools of M8** | `cargo-license` has not been run; the installer and signing are not chosen yet (an FFmpeg build is recommended: section 4.1). | Run the inventory in section 8 and fill sections 5 to 7. |

> **Decision 2026-10-15:** (owner; `.agents/CONTEXT.md` Known conflicts 32) CUDA is developer-only and never shipped (the shipped Windows build is `onnxruntime-windowsml`, DirectML then the CPU), so blocker 4 no longer applies to a release; blocker 4b replaces it.

## 2. The models

### 2.1 What is used (verified 2026-10-07)

Source: the official InsightFace model zoo,
<https://github.com/deepinsight/insightface/tree/master/model_zoo>, release assets
`https://github.com/deepinsight/insightface/releases/download/v0.7/<pack>.zip`.
Licence as stated there: "ALL models are available for non-commercial research purposes only."
Commercial use needs a separate licence from InsightFace (their site's licensing page).

| Pack | Detector | Recogniser | Zip SHA-256 |
|---|---|---|---|
| `buffalo_l` (**selected**) | SCRFD-10GF `det_10g.onnx` | ResNet50 on WebFace600K `w600k_r50.onnx` | `80ffe37d8a5940d59a7384c201a2a38d4741f2f3c51eef46ebb28218a7b0ca2f` |
| `buffalo_sc` (downloaded, not used) | SCRFD-500MF | MobileFaceNet on WebFace600K | `57d31b56b6ffa911c8a73cfc1707c73cab76efe7f13b675a05223bf42de47c72` |
| `antelopev2` (downloaded, not used) | SCRFD-10GF (same bytes as `det_10g`) | ResNet100 on Glint360K | `8e182f14fc6e80b3bfa375b33eb6cff7ee05d8ef7633e738d1c89021dcf0c5c5` |

File hashes and the selection record: [`reference-model-selection.md`](reference-model-selection.md).
The weights are local files (`local-models/`, `*.onnx` are Git-ignored) and every installed package
manifest records them as `redistributable: false`.

### 2.2 The architectures

SCRFD and ArcFace are published methods; the *architecture* is not the issue here, the *trained
weights* and their *training data* are. A model trained by the owner on data the owner may use would
carry no third-party weight licence.

### 2.3 Training-data terms (not verified)

The WebFace600K and Glint360K training sets behind these weights come with their own terms, which
may restrict commercial use of models trained on them, independent of InsightFace's own licence. Any
replacement weights need the same check. From search results only (not verified): the ONNX Model Zoo
`arcfaceresnet100-8.onnx` is listed under Apache-2.0 and was trained on MS1M-derived data; the status
of that training data must be checked before anyone relies on it.

## 3. Our own code

- No `LICENSE` file exists. Decide before any sharing: proprietary, or an open licence. Whether a
  chosen licence fits the dependencies depends on how the product is distributed: the notice and
  source obligations of the licences below (MPL-2.0, OFL-1.1, Apache-2.0, LGPL builds of FFmpeg) must
  be reviewed for the actual distribution, not assumed.
- **Authorship.** Much of the code was written with an AI coding assistant under the owner's
  direction. Whether and how that affects ownership or licensing differs by jurisdiction and is a
  question for the owner's lawyer before commercial use; record the assistant's involvement honestly
  rather than assuming it away.
- Specs, plans and documents under `docs/` are the owner's/assistant's own text.

## 4. Runtime libraries

| Component | Licence | Where used | Note |
|---|---|---|---|
| ONNX Runtime (`onnxruntime` 1.30.0, CPU) | MIT | the ML worker off Windows (Linux CI), through an environment marker since 2026-10-15 | verified from package metadata |
| ONNX Runtime Windows ML (`onnxruntime-windowsml` 1.30.0.202609102321) | MIT (wheel metadata `License: MIT License` and its `LICENSE`, "Copyright (c) Microsoft Corporation", read 2026-10-15) | **the shipped Windows build** (owner decision 2026-10-15): the ML worker, DirectML then the CPU | 74 MB installed. Ships `ThirdPartyNotices.txt` and a `Privacy.md` stating that official builds send ONNX Runtime trace events through Windows' ETW telemetry, on by default and subject to the user's Windows diagnostic-data consent; whether the worker should turn it off (`onnxruntime.disable_telemetry_events()`) is a follow-up, not decided here |
| Microsoft DirectML (`DirectML.dll` 1.15.4, "DirectML Redistributable Library", bundled in `onnxruntime-windowsml`) | Microsoft Software License Terms for DirectML (proprietary), read 2026-10-15 from the `LICENSE.txt` of the matching `Microsoft.AI.DirectML` 1.15.4 NuGet package | GPU inference on Windows | Section 1a permits copying and distributing the software "in applications and services you develop" that run on Windows and Xbox; no reverse engineering, no removing Microsoft's notices, no stand-alone redistribution (3e); section 2 says the software may collect usage data. The wheel itself does not carry these terms (they were read from the NuGet package of the same version), so whether they are the terms that govern the copy inside the wheel is an inference, not verified; ship the terms file with the installer. **2026-11-10:** the terms text is kept in `packaging/third-party/DirectML-LICENSE.txt` and added to the notices file; the wheel's `DirectML.dll` (SHA-256 `89fcd116...`) is **not** byte-identical to the NuGet 1.15.4 `bin/x64-win/DirectML.dll` (`9c9e6d82...`), so the inference stays unverified |
| ONNX Runtime GPU (`onnxruntime-gpu` 1.23.2) | MIT (its own files) | optional CUDA path, installed as a machine-local runtime library | the CUDA/cuDNN files it needs are NVIDIA's, next row |
| NVIDIA CUDA runtime 12.9, cuDNN 9.27, cuBLAS, cuFFT, cuRAND, NVRTC, nvJitLink (pip `nvidia-*-cu12`, installed 2026-10-07 into the Git-ignored `local-models/ort-gpu`) | NVIDIA proprietary licences (not verified in detail) | GPU inference only (`FACEIDENTIFY_ORT_GPU_DIR`) | redistribution inside an installer is governed by NVIDIA's terms; read them per file before shipping |
| ONNX Runtime DirectML builds (`onnxruntime-directml` 1.23.0, `onnxruntime-windowsml` 1.30.0) | MIT (wheel `LICENSE`); each bundles Microsoft's `DirectML.dll`, whose redistribution terms are not verified | **evaluated only** (2026-10-15, installed into a scratch folder outside the repository, never a dependency) | candidate shipped build, owner decision pending (`docs/research/onnx-runtime-gpu-packaging.md`); read the `DirectML.dll` terms before shipping |
| USearch (`usearch` 2.26.2) | Apache-2.0 | the vector index | verified |
| `av` (PyAV) 19.0.2 Windows wheel, **evaluated and rejected** (2026-11-09) | wheel metadata `BSD-3-Clause` for PyAV's own code; **bundles `libx264` and `libx265`** (section 4.1) | evaluated only, in a scratch environment outside the repository, never a dependency | fails D2 (no GPL components); section 4.1 |
| FFmpeg 9.0.2 LGPL shared build for Windows (BtbN `ffmpeg-n9.0.2-39-g7adfbe40dc-win64-lgpl-shared-9.0.zip` of the month-end release `autobuild-2026-10-31-12-59`, re-pinned 2026-11-10 from the `-48-gd4070a14ce` build first read; `ffmpeg.exe` and `ffprobe.exe` run as subprocesses) | LGPL-3.0-or-later (its `LICENSE.txt`; `--enable-version3`, no `--enable-gpl`, no `--enable-nonfree`), read 2026-11-09 and again for the re-pinned build 2026-11-10 | **used by M6 video** (step 3: import and probe; confirmed 2026-11-10, section 4.1); M7 cameras planned; a review of the libraries linked in it is still owed (section 4.1) | the third-party libraries linked inside it are not individually read; section 4.1 |

> **Decision 2026-12-11:** The owner approved correcting the generated FFmpeg notice after the
> previous generator labelled this pinned build `LGPL-2.1-or-later`. The verified cached archive's
> `LICENSE.txt` contains LGPL version 3, its `ffmpeg -version` reports `--enable-version3` without
> `--enable-gpl` or `--enable-nonfree`, and `ffmpeg -L` states version 3 or later. The generator
> identifies this build as `LGPL-3.0-or-later`. The [FFmpeg licence guide](https://github.com/FFmpeg/FFmpeg/blob/master/LICENSE.md)
> explains the version option. Linked-library and distribution obligations still need their own
> review before sharing an installer; this correction does not establish release compliance.

> **Decision 2026-10-15:** (owner; `.agents/CONTEXT.md` Known conflicts 32) `onnxruntime-windowsml` 1.30.0 is the shipped Windows build and a dependency (rows above); `onnxruntime-directml` stays evaluated only. The `DirectML.dll` terms were read (row above); CUDA is developer-only and never shipped, so the NVIDIA libraries are not part of a release (blocker 4).

### 4.1 Video: PyAV and FFmpeg (D2, read 2026-11-09)

M6 D2 asks for a pinned LGPL-only FFmpeg and ffprobe with no GPL components (x264, x265), plus PyAV. What was
inspected, in a scratch virtual environment and folders outside the repository (nothing was added to the project):

**PyAV 19.0.2, Windows wheel `av-19.0.2-cp312-abi3-win_amd64.whl` (PyPI; 28,150,949 bytes; SHA-256
`3ce5a1d7b916d13c16ac58f1756f0fee4af2d53f02bc1403e18550b50d375a22`). Not LGPL-only.**
- *Verified by reading:* the wheel metadata says `License-Expression: BSD-3-Clause` (PyAV's own code) and ships
  only PyAV's `LICENSE.txt` and `AUTHORS`: **no FFmpeg, x264 or x265 licence text**. It bundles FFmpeg 9.0.2
  as `av.libs/avcodec-63`, `avformat-63`, `avfilter-12`, `avutil-61`, `swscale-10`, `swresample-7` and
  `avdevice-63`, plus `libx264-165`, `libx265`, `libvpx`, `libsvtav1enc`, `libdav1d`, `libopus`, `libwebp`,
  `libvpl` (Intel) and others. The configuration string read from the DLLs has `--enable-version3`,
  `--enable-libx264`, `--enable-libx265`, `--enable-libvpx`, `--enable-libsvtav1`, `--enable-nvenc`,
  `--enable-nvdec`, `--enable-amf`, `--enable-libvpl` and `--enable-mediafoundation`, and no `--enable-gpl`.
  The import table of `avcodec-63.dll` names `libx264-165-...dll` and `libx265-...dll`, so they cannot be
  deleted from the wheel. PyAV's wheel builder (`pyav-ffmpeg`, `scripts/build-ffmpeg.py` and its README) lists
  x264 and x265 as enabled packages. The installed package reports encoders `libx264` and `libx265`.
- *Unexplained:* `avcodec_license()` and `avutil_license()` called through `ctypes` return "LGPL version 3 or
  later" although x264 and x265 are linked. A compile-time flag is not evidence about the DLLs shipped
  beside it; this is not relied on.
- *Assumed, not verified in the wheel:* x264 and x265 are GPL-2.0-or-later upstream. Their DLLs carry no
  readable licence text.
- *Can PyAV's bundled FFmpeg alone probe and decode?* Yes (verified): it opened an MP4, reported container,
  stream, duration and frame rate, and decoded every frame with exact presentation timestamps in the stream's
  time base; H.264, HEVC, VP9, AV1, MPEG-2 and ProRes decoders are present. It is the smaller option
  technically (one 28 MB wheel, no separate binary) and is rejected only on licence grounds.

**FFmpeg 9.0.2 LGPL shared build for Windows x64, recommended candidate.** BtbN FFmpeg-Builds (the repository has moved to
`github.com/FFmpeg-Builds/FFmpeg-Builds`), release `autobuild-2026-11-09-12-42`, asset
`ffmpeg-n9.0.2-48-gd4070a14ce-win64-lgpl-shared-9.0.zip`, 76,530,124 bytes, SHA-256
`b0981aea79d223dd78e769ce3c9106e4b3f62f56464e243537e8976d957bb2a6` (GitHub's digest, the release's
`checksums.sha256` and a download made here agree). The version is FFmpeg tag n9.0.2 plus 48 commits
(`gd4070a14ce`), built 2026-11-09.
- *Verified by reading and running:* `LICENSE.txt` is the GNU LGPL version 3; `ffmpeg -L` prints the LGPL v3
  notice; the configuration has `--enable-version3`, `--disable-libx264`, `--disable-libx265`, no
  `--enable-gpl` and no `--enable-nonfree`; `ffmpeg -encoders` lists no `libx264` or `libx265`. The build
  recipe (`variants/win64-lgpl-shared`, `defaults-lgpl.sh`: `--enable-version3 --disable-debug`,
  `LICENSE_FILE=COPYING.LGPLv3`) agrees. Decoders present: H.264, HEVC, VP8, VP9, AV1, MPEG-2, MPEG-4, MJPEG,
  ProRes. Devices: DirectShow (`dshow`, for M7), `gdigrab`, `lavfi`. Run on this machine: `ffprobe` JSON of an
  H.264 MP4 (stream, duration, frame rate, per-frame `pts` and `pts_time`); `ffmpeg -vf fps=5,showinfo -f
  rawvideo -pix_fmt rgb24 pipe:1` wrote the expected 15 frames of 3 s with `pts_time` on standard error;
  `-ss` seeking; a truncated file fails with exit status 1 ("moov atom not found"). Unpacked it is 181 MB
  (`avcodec-63.dll` 91 MB; `ffplay.exe`, 19 MB, is not needed).
- *Not verified:* the licences of the libraries linked statically or dynamically inside the DLLs (it lists,
  among others, openh264, kvazaar, libvvenc, libaom, rav1e, libsrt, libzmq, libssh, libsoxr, libplacebo,
  twolame, opencore-amr, zimg, libass; several are LGPL or MPL, one or two are BSD or Apache), their notices,
  and any patent position of the codecs (OpenH264's patent grant covers Cisco's own binaries only). Whether
  the BtbN scripts are themselves redistributable was not read. Obligations if it is ever distributed: ship
  `LICENSE.txt`, keep the DLLs replaceable (shared build, dynamic linking), keep the exact build
  configuration, and offer the corresponding source (FFmpeg `gd4070a14ce` and the BtbN scripts).
- *Pinning:* BtbN autobuilds are rolling and old ones are removed, so the URL is not a pin. The pin is the
  SHA-256 above; mirror the exact zip into the Git-ignored local runtime store and verify the hash on
  install.

**Options checked and the recommendation (decision 2026-11-10, delegated; pending the orchestrating
session's confirmation).**
1. *The PyAV wheel as it is.* Technically simplest; fails D2 (hard-linked x264 and x265), carries no licence
   texts. Acceptable for a machine on which the application is never given to anyone (GPL conditions apply
   on distribution), but then a public release needs the decoder replaced, which is rework late.
2. *An older PyAV wheel.* Not tested. `pyav-ffmpeg` is the same builder across versions, so an older wheel
   is expected to bundle x264 as well (an assumption); nothing suggests one that does not.
3. *PyAV built from source against the LGPL shared build above* (its zip carries the headers and import
   libraries). Possible in principle, not tried: it needs Cython and the MSVC build tools and a build of
   PyAV on Windows that the project would have to maintain and cache in CI, and the result is not on PyPI,
   so `uv` cannot lock it by hash the way it locks wheels.
4. *Decode through the pinned LGPL `ffmpeg` and `ffprobe` over pipes, with no PyAV.* Allowed by
   `docs/research/tech-stack.md` section 6 ("that flow may use direct FFmpeg subprocess/pipe processing")
   and by the M6 plan ("direct FFmpeg pipes are allowed where PyAV fails a flow"). Verified above to give
   probe metadata, exact per-frame presentation times, sampled raw frames and seeking.
- **Recommendation: option 4.** It is the only option checked whose own licence and configuration meet D2 (the licences of the libraries linked inside it are still to be reviewed, above) with an artifact that exists today, it adds
  no Python dependency, it reuses the same binary for M7's DirectShow capture, and the hash-pinned zip is
  checkable. Costs: a 181 MB runtime package (about 150 MB without `ffplay`), one subprocess per chunk or
  stream, and M6 step 4 parses `pts_time` from `showinfo` or `ffprobe` instead of reading `frame.pts`.
  M6's step text that says "PyAV" is then read as "the pinned ffmpeg over a pipe"; the step 3 PR that adds
  the runtime states this. Reversal to option 1 for personal use only is a one-adapter change and would add a
  public-release blocker (below). `docs/research/tech-stack.md` and the specs are not edited by this record.

> **Decision 2026-11-10:** (delegated by the owner; recommendation pending the orchestrating session's
> confirmation) option 4. Until confirmed, M6 step 3 must not add `av` to `pyproject.toml`.

> **Decision 2026-11-10:** (orchestrating session, under the owner's delegation; the owner may reverse
> it) option 4 is confirmed: no PyAV, the pinned LGPL `ffmpeg` and `ffprobe` over pipes. **The pin moves**
> to `ffmpeg-n9.0.2-39-g7adfbe40dc-win64-lgpl-shared-9.0.zip` of the month-end release
> `autobuild-2026-10-31-12-59` (76,576,818 bytes, SHA-256
> `e907b01fa4783913151237e37df2a10fa97d99a1598a021bf59d4ae62ffed4c0`, GitHub's digest and a download made
> here agree), because BtbN prunes daily builds after about two weeks but keeps each month's last one, so
> CI and a later install can still fetch it. Verified on the re-pinned build, 2026-11-10: `LICENSE.txt` is
> the LGPL v3, `-version` shows `--enable-version3 --disable-libx264 --disable-libx265` and no `--enable-gpl`
> or `--enable-nonfree`, `-L` prints the LGPL v3 notice, and the encoders include OpenH264 but no libx264 or
> libx265. Installed by `scripts/install_ffmpeg.py` (checks the hash, unpacks `bin` and `LICENSE.txt` into
> `<local state>/runtime/ffmpeg`); CI downloads the same zip, caches it by its hash and installs it the same
> way. [Entry](../implementations/2026-11-10-m6-step3-video-import.md).

> **Decision 2026-12-09:** Compatible system FFmpeg/ffprobe may be used for personal use, including a separately installed GPL-enabled build. The pinned LGPL build may be downloaded and checksum-verified when needed. System binaries are not bundled by this change; licences and distribution implications need review before release.

### 4.2 HEIC pictures: `pillow-heif` rejected, the pinned FFmpeg used (read 2027-01-02)

HEIC photographs (phones) are decoded by the pinned LGPL FFmpeg of section 4.1, as a subprocess, to an
uncompressed BMP that Pillow then reads. **No new dependency, no new file in the installer.**

- *`pillow-heif` 1.9.0, Windows wheel `cp312-win_amd64` (read 2027-01-02): rejected.* Its own code is
  BSD-3-Clause, but its `LICENSES_bundled.txt` says "License for pillow-heif binary wheels: GPLv2, due to base
  library licenses": the wheel ships `libx265` 4.3 (GPL-2.0, 22.7 MB, an encoder the application would never call),
  `libheif` 1.23.7 and `libde265` 1.1.3 (LGPL-3.0) and the MinGW runtime. It fails the same rule as PyAV
  (section 4.1, D2: no GPL components), and `libheif` is linked against `libx265`, so the DLL cannot be dropped.
  It would also add about 27 MB to the installer. Building `libheif` without x265 was not attempted: it would be
  a library the project builds and patches itself on Windows.
- *The pinned FFmpeg (`n9.0.2-39-g7adfbe40dc`, read 2027-01-02).* `--enable-version3`, no `--enable-gpl`, no
  `libx265`. Its own `hevc` decoder, its `mov` demuxer (HEIF items, tile grids, `irot` and `imir`) and its `bmp`
  encoder are what is used. Verified on made-up files against `libheif` 1.23.7: a single image, a phone-style
  grid of tiles cut back to the photograph's size with a thumbnail beside it, and all 30 combinations of
  `irot` (none, 0 to 3), `imir` (none, 0, 1) with and without the thumbnail: the same size and orientation
  every time, and pixels within 2 of 255 (different YUV to RGB rounding). The thumbnail never replaced the
  picture. FFmpeg runs in its own process, so a crash there cannot take the backend down, and the
  file is given to that one process only. Not checked: FFmpeg's history of security fixes in its `mov`
  demuxer; the pin has to be moved when one matters, as for video.
- *Windows' own HEIF codec* (Store extensions): not installed by default, and not something an installer can
  rely on. Not used.

**HEVC patents.** Decoding HEIC is decoding H.265, which the bundled FFmpeg already does for every video. A
release that is sold or given to others needs the owner's lawyer to say whether HEVC decoding needs a patent
licence (the pools are Access Advance and Via LA); this change adds a use of the codec, not the codec. Windows
and every phone maker pay for theirs; this product does not.

## 5. Python dependencies (verified from installed metadata, 2026-10-07)

Runtime: `alembic` 1.20.0 MIT; `fastapi` 0.142.2 MIT (with `starlette` 1.7.0 BSD-3-Clause and
`pydantic` 2.13.5 MIT); `numpy` 2.5.3 BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0; `pillow`
12.3.0 MIT-CMU (its wheel bundles libavif 1.4.2 BSD-2-Clause with the dav1d 1.5.3 decoder,
BSD-2-Clause, used to read AVIF pictures since 2026-10-15, issue 188; the bundled aom 3.14.1,
BSD-2-Clause with the AOMedia patent licence, is only an encoder, which the application never calls); `sqlalchemy` 2.0.54 MIT; `uvicorn` 0.54.0 BSD-3-Clause; `websockets` 17.2
BSD-3-Clause; `usearch` Apache-2.0; `onnxruntime` MIT (off Windows); `onnxruntime-windowsml` MIT with Microsoft's `DirectML.dll` (on Windows, since 2026-10-15; section 4).
Development only (not shipped): `pytest` 9.1.1 MIT; `pytest-asyncio` 1.4.0 Apache-2.0; `pytest-cov`
7.1.0 MIT (with `coverage` 7.16.1 Apache-2.0); `httpx` 0.28.1 BSD-3-Clause; `hypothesis` 6.168.1
**MPL-2.0** (file-level copyleft; fine as a test tool, do not bundle); `ruff` 0.16.8 MIT; `mypy` 2.3.1
MIT; `onnx` 1.23.1 Apache-2.0.
This is the list of **direct** dependencies. Transitive packages were not individually reviewed:
regenerate with the commands in section 8 before a release.

## 6. Front end (verified from `node_modules` metadata, 2026-10-07)

Direct runtime packages: `react` and `react-dom` 19.3.0 MIT; `react-router` 8.4.0 MIT;
`@tanstack/react-query` 5.104.1 MIT; `zustand` 5.0.15 MIT; `tailwindcss` and `@tailwindcss/vite` 4.3.3
MIT; `radix-ui` 1.6.7 MIT; `shadcn` 4.21.0 MIT (its components are copied into the repo; keep its
licence notice); `class-variance-authority` 0.7.1 Apache-2.0; `cn` 0.4.0 MIT; `tw-animate-css` 1.4.0
MIT; `lucide-react` 1.47.0 **ISC** (icons); `@tauri-apps/api` 2.11.1 Apache-2.0 OR MIT;
`@fontsource-variable/geist` 5.3.0 **OFL-1.1** (the Geist font: bundling is allowed, selling the font
alone is not, and the reserved font name must not be reused for a modified font).
Build and test only (direct): `vite` 8.3.0, `vitest` 5.0.1, `@vitejs/plugin-react` 6.1.1, `jsdom` 30.1.1,
`ws` 8.22.0, `openapi-typescript` 7.13.0, `oxlint` 1.85.0, `@testing-library/dom` 10.4.2,
`@testing-library/jest-dom` 7.0.1, `@testing-library/react` 16.3.3, `@testing-library/user-event`
14.6.7, `@types/node` 24.13.6, `@types/react` 19.3.0, `@types/react-dom` 19.3.0, `@types/ws`
8.18.2: all MIT; `typescript` 6.0.3 Apache-2.0. At the repository root: `@tauri-apps/cli` 2.11.5
`Apache-2.0 OR MIT` (the Tauri build command).
A bundle shipped to users must carry the notices these licences require (MIT, ISC, Apache-2.0 and
OFL all require the licence text to travel with the software): generate a third-party notices file
at packaging time (M8).

## 7. Desktop shell, build and packaging (not verified)

Rust crates used directly (`desktop/src-tauri/Cargo.toml`): `tauri` (MIT OR Apache-2.0 as far as is
known), `tauri-plugin-log`, `tauri-plugin-dialog`, `tauri-plugin-single-instance`, `serde`,
`serde_json`, `log`, `base64`, `getrandom`; build: `tauri-build`; dev: `tempfile`. All are expected
to be MIT and/or Apache-2.0 but **none has been checked**: run `cargo license` (or `cargo deny`) before a release.
Not chosen yet (M8), each needing a row when it is: FFmpeg for video (recommended: section 4.1; an LGPL build is
usable in a closed product only if its conditions are met: dynamic linking, the exact build
configuration, the licence text and notices, a source offer where it applies, and the user's ability to
replace the library; a GPL or `--enable-nonfree` build is not suitable for a closed product); PyInstaller or another bundler for the Python sidecar; the Windows installer toolkit; code
signing; the Python and Node distributions that would be shipped (the Python licence is permissive).

**Inventory run 2026-11-10 (M8 step 1, `scripts/generate_notices.py --check`):** the runtime closures are
390 components (30 Python, 91 JavaScript bundled by Vite, 269 Rust crates for the Windows shell), all with an
SPDX or declared licence and none GPL, AGPL or SSPL. Permissive: MIT, Apache-2.0, BSD, ISC-like, 0BSD, Zlib,
Unlicense, Unicode-3.0, PSF-2.0, MIT-CMU, OFL-1.1. **MPL-2.0 in six places** (file-level copyleft; unmodified
use only needs the source kept available): Python `tqdm` (MPL-2.0 AND MIT) and the Rust crates `cssparser`,
`cssparser-macros`, `dtoa-short`, `option-ext`, `selectors`. 14 packages ship no licence file and are listed
as "declared licence only". The notices file is generated at build time; this section 7 is no longer
"not verified" for the packages that were present, but the review of each licence's obligations is not done.

**Build tool added 2026-11-10 (M8 step 2): PyInstaller 6.22.3** (and its `build` group packages
`pyinstaller-hooks-contrib`, `altgraph`, `pefile`, `pywin32-ctypes`, `setuptools`, `packaging`). PyInstaller is
GPL-2.0-or-later with a bootloader exception: the frozen application it produces may carry any licence (stated
from its published terms, not re-read here). It is a build tool: none of these packages is in the runtime closure
of the notices file except what the bootloader embeds. The frozen folder also holds the Python 3.12 runtime
(PSF), OpenSSL (Apache-2.0), SQLite (public domain) and Microsoft's Visual C++ runtime DLLs, whose notices the
installer must carry (step 3).

## 8. How to regenerate the inventory

These print name, resolved version and licence, and work in PowerShell and Git Bash alike:

```bash
# Python (every installed package)
uv run python -c "from importlib.metadata import distributions as d; [print(x.metadata['Name'], x.version, x.metadata.get('License-Expression') or x.metadata.get('License')) for x in sorted(d(), key=lambda y: y.metadata['Name'].lower())]"
# JavaScript (every package under node_modules)
node -e "const fs=require('fs'),path=require('path');const walk=d=>{for(const n of fs.readdirSync(d)){if(n.startsWith('.'))continue;const p=path.join(d,n);if(n.startsWith('@')){walk(p);continue}try{const j=JSON.parse(fs.readFileSync(path.join(p,'package.json')));console.log(j.name,j.version,typeof j.license==='object'?j.license.type:j.license)}catch(e){}}};walk('node_modules')"
# Rust (after installing cargo-license)
cargo license --manifest-path desktop/src-tauri/Cargo.toml
```

## 9. Obligations that are not licences

A product that recognises faces is regulated apart from the licences above. Examples to take advice
on before commercial use (not exhaustive, not advice): the EU GDPR (biometric data for identification
is special-category data, Article 9) and the EU AI Act's rules on biometric identification; Illinois
BIPA and similar US state laws (written notice and consent, retention schedules, private rights of
action); CCPA/CPRA; local rules on video and camera surveillance (M7). The product's design already
helps (everything local, user-controlled deletion and forgetting, query-is-not-ingest), but none of
that replaces consent and retention rules for other people's faces.

## 10. Datasets and training data

**FaceIdentify does not train or fine-tune any model.** The two networks it runs (a face detector and a
face recogniser) are third-party pretrained weights used **unmodified** (section 2), so the project has no
training set of its own. The datasets that matter are therefore (a) the data *upstream* trained the weights
on, whose terms may affect training and downstream commercial use of the weights (subject to
verification: none of it has been read at source), and (b) the data *we* use to evaluate and calibrate them. If the
project ever trains or fine-tunes a model, every training set is added here in the same change.

### 10.1 Data the pretrained weights were trained on (not ours; terms not verified)

| Dataset | Behind which weights | Used here | Status of its terms |
|---|---|---|---|
| WebFace600K (derived from WebFace260M) | `buffalo_l` recogniser `w600k_r50.onnx` (selected); `buffalo_sc` | `buffalo_l` yes; `buffalo_sc` downloaded, not used | **Not verified.** Its own terms may restrict commercial use of models trained on it, independent of InsightFace's licence (section 2.3). |
| WIDER FACE (as the SCRFD paper reports training SCRFD) | `buffalo_l` detector `det_10g.onnx` | yes | **Not verified, twice over:** this is the paper-level training data of the SCRFD method, and the link from that paper to this exact model-zoo checkpoint is **not documented** here; the dataset's terms were not read at source either. An open question for any commercial release. |
| Glint360K | `antelopev2` recogniser `glintr100.onnx` | downloaded, **not used** | Not verified; irrelevant unless that package is adopted. |
| MS1M-derived data | `arcfaceresnet100-8.onnx` (ONNX Model Zoo, Apache-2.0), considered as an alternative | **not used** | Search results only, **not verified** (section 2.3): neither the licence listing nor the training-data attribution was read at source. |

### 10.2 Data we use to evaluate and calibrate (ours to account for)

| Dataset | Role | Size and provenance | Terms | Committed? |
|---|---|---|---|---|
| **Wikimedia Commons public-domain photographs** (`evaluation/build_commons_dataset.py`) | Measuring recognition (TST-044, TST-057A/B) and the operating point; the pool the owner reviews with `evaluation/label_review.py` | 44 people, 662 photographs on this machine, every one marked `public domain` by Commons' own metadata; only allow-listed statuses (`Public domain`, `PD-USGov*`) are kept | Public-domain copyright does **not** remove personality, privacy or biometric-data rights of the people shown. | **No**: `evaluation/datasets/` is Git-ignored; never redistributed |
| NASA test pictures from Wikimedia Commons (`local-models/images`) | Local smoke tests of the runtime | a handful of files | public domain per Commons | No (local only) |
| Owner-supplied photographs | The independent smoke test for TST-057A; any future private evaluation | the owner's own data | the owner's private data | No; stays local |

Honest limits of the Commons set, which matter for any claim built on it:

- **Its identity labels are Commons categories, not verified identity.** A human review is in progress
  (R5; owner, from 2026-10-12): decisions, reviewer, time and photograph digests are kept in the local
  `review/decisions.jsonl`, and only verified labels enter the verified manifest. Quality numbers are
  reported against provisional labels until then.
- **What the local manifest records.** Each of the 662 entries holds the file, the Commons title, the
  thumbnail URL and the licence name. The builder script is written to also record author, credit, source
  page, acquisition time and SHA-256, but the manifest currently on disk was built without them: those
  must be re-collected before any decision to share or publish the set. The review utility records a
  SHA-256 per photograph it reviews.
- The set is small, formal and skewed toward adults photographed officially; it is a development aid,
  not a benchmark.
- **LFW and CelebA (both downloaded and evaluated 2026-10-13):** ready-labelled research datasets the owner
  downloads and imports locally with `evaluation/import_labelled_dataset.py` (labels by their creators, not
  verified here). **Sources (owner, 2026-10-13):** LFW from the Kaggle mirror
  <https://www.kaggle.com/datasets/jessicali9530/lfw-dataset> (the original is the UMass LFW page; the mirror's
  licence field was read on 2026-10-15 and grants nothing, section 10.3); CelebA from the creators'
  page <https://mmlab.ie.cuhk.edu.hk/projects/CelebA.html> (its `README.txt` states non-commercial research use).
  **Terms: see section 10.3**; both are research datasets; they stay local, are never committed or
  redistributed, and their people may also appear in the recogniser's training data (evaluation
  leakage). Terms evidence is in section 10.3 (issue 183: CelebA agreement read, individual image rights unverified; LFW stays permission-unverified, owner decision 2026-11-14) and the artifact-exclusion audit in section 10.4.
- **Celebrity portraits from Wikimedia Commons (`evaluation/datasets/celebs-commons`, from 2026-10-14):**
  read with `collect_commons_portraits.py --licence free` (the owner's script, reviewed and fixed). Each
  file's licence (public domain, CC0, CC BY or CC BY-SA 2.0 to 4.0; never NC or ND), licence URL, author,
  credit and source page are in the local manifest; Commons' metadata is taken as given and flagged
  `rights_reviewed: false`. CC BY and BY-SA ask for attribution (and share-alike for adaptations): the
  manifest keeps what attribution needs, but keeping it privately is not a compliance statement for
  any future sharing; the files stay local and are never redistributed.
- **`MyFaces/` (owner's own photographs, 11 files, 2026-10-13):** local only and Git-ignored. Used only to
  measure the detector on the owner's own pictures; never committed, uploaded or shared; the owner's
  own pictures as supplied by the owner (who took them and under what rights is not verified here),
  and biometric data like the others.
- The Commons set above is **parked**, not removed: its review log and exports stay for later.

### 10.3 LFW and CelebA terms: evidence record (rechecked 2026-12-20)

This is a **reading of published terms by an engineer's assistant, not legal advice.** Quotes are kept
to a few words; everything else is a summary. It covers the two **datasets** only. The licences of the
InsightFace model weights, their training data and every other dependency are separate records
(sections 2 to 9); nothing here decides them and nothing there decides this.

> **Decision 2026-11-14 (owner):** CelebA's official agreement is verified: non-commercial research
> only under its published terms, redistribution restricted, citation required. LFW stays
> **permission-unverified** for redistribution and commercial use, under a conservative release gate,
> until authoritative evidence is found. A documented decision is not a completed implementation, so
> issue 183 is not closed by this record.

The project retains that citation requirement. On re-reading the CelebA page on 2026-12-13,
its Citation section supplies the reference but does not explicitly state that citation is a condition
of the agreement. The page also says the images are not MMLAB's property; its stated research scope
does not establish clearance from the individual rights holders for this project's particular use.

**Recheck 2026-12-20:** The [official CelebA agreement and citation](https://mmlab.ie.cuhk.edu.hk/projects/CelebA.html)
were accessible and remain consistent with the restrictions and citation distinction below. The
[LFW technical report](https://people.cs.umass.edu/~elm/papers/lfw.pdf) was accessible and describes
the benchmark's source photographs; it does not establish permission for this project's use. The
live LFW page was inaccessible through the author’s web tool; a parallel research check reported the archived snapshot inaccessible through its web tool;
the 2026-11-14 archived reading below is historical evidence, not a verification of current terms.
Neither LFW permission nor CelebA individual image-rights clearance has been established.

**Class A: directly verified** (read by this project at the official page, or at the Internet Archive's copy of the official page where the row says so)

| Fact | Source and access date |
|---|---|
| CelebA is "non-commercial research purposes" only; users may not reproduce, copy, sell, trade, resell or exploit images or derived data commercially | <https://mmlab.ie.cuhk.edu.hk/projects/CelebA.html>, Agreement section, read 2026-10-15, 2026-11-14 and 2026-12-13 |
| CelebA: no copying, publishing or distributing any portion; copies for internal use at a single site within one organisation are allowed | same page, re-read 2026-12-13 |
| CelebA: images are not MMLAB's property; MMLAB is not responsible for their content; MMLAB may terminate access at any time; identities released on request, research only; no open licence named | same page, re-read 2026-12-13 |
| CelebA provides a citation: Liu, Luo, Wang, Tang, "Deep Learning Face Attributes in the Wild", ICCV 2015. The project requires its use; the page does not explicitly make citation an agreement condition | same page, Citation and Agreement sections, 2026-12-13 |
| The official LFW page states **no licence, copyright notice or terms of use**. It carries a DISCLAIMER that LFW is a public benchmark for face verification and that performance on it must not be used to conclude an algorithm suits any commercial purpose. That is a statement about benchmarking, not a grant or a refusal of rights | Internet Archive copy of <http://vis-www.cs.umass.edu/lfw/> taken 2025-01-05 (page text "last updated: 2018/01/09"), read 2026-11-14 |
| The LFW `README.txt` (same archive snapshot) describes the files, protocols and 250x250 Viola-Jones crops; it contains no licence, redistribution or commercial-use text (searched for licen, copyright, redistrib, commercial, permission, terms, rights: no hit) | archived `README.txt` of the 2025-01-05 snapshot, read 2026-11-14 |
| LFW's technical report states no licence; the images are pre-existing news photographs gathered from the web | <https://people.cs.umass.edu/~elm/papers/lfw.pdf>, read 2026-10-15 |
| The Kaggle mirror's licence field reads "Other (specified in description)" and the description specifies none; it points to the UMass page and asks for the two citations below | <https://www.kaggle.com/api/v1/datasets/view/jessicali9530/lfw-dataset> (HTTP 200), read 2026-10-15 and again 2026-11-14 |

**Class B: reported by secondary sources** (not relied on, recorded so nobody mistakes them for terms)

- A third-party catalogue listing LFW's licence as "Other", and scikit-learn's BSD marking (which covers
  its loader code only). These are not terms and were not relied on (seen 2026-10-15; not re-fetched
  2026-11-14).
- Kaggle's licence field and the mirror's open download URL are the uploader's metadata. An uploader
  cannot grant rights in the news photographs, and the creators' page grants none to inherit.

**Class C: unknown** (no authoritative evidence found; each is treated as **not permitted**)

- Whether the LFW creators permit redistribution of the images, in any variant.
- Whether any commercial use of the images, or of anything derived from them, is permitted.
- Who holds the rights in the individual news photographs and whether they were cleared for any use
  beyond research reference.
- Whether results measured on LFW may be published in a commercial context.
- Whether the Wayback copy of the official page matches the live page today (the live host could not
  be reached; the snapshot is 2025-01-05).

**Attempts to reach LFW's own terms** (every attempt, failures included)

| Date | Route | Result |
|---|---|---|
| 2026-10-13 | `http://vis-www.cs.umass.edu/lfw/` from the owner's machine | host did not resolve (issue 183's report) |
| 2026-10-15 | http, https and the README path, fetch tool and local session | DNS failure; Wayback blocked by the fetch tool |
| 2026-10-15 | same host from a cloud session | egress proxy refused the connection (502); `web.archive.org` refused |
| 2026-11-14 | `http://vis-www.cs.umass.edu/lfw/` with the fetch tool and with `curl` (also https and `README.txt`) | `getaddrinfo ENOTFOUND` / curl error 6, could not resolve host |
| 2026-11-14 | `https://web.archive.org/web/2024/http://vis-www.cs.umass.edu/lfw/` with the fetch tool | refused by the tool ("unable to fetch from web.archive.org") |
| 2026-11-14 | `https://archive.org/wayback/available?url=vis-www.cs.umass.edu/lfw/` with `curl` | HTTP 200: names a snapshot of 2025-01-05 |
| 2026-11-14 | `http://web.archive.org/web/20250105180242/http://vis-www.cs.umass.edu/lfw/` and its `README.txt` with `curl` | HTTP 200; read; no licence or terms found (Class A) |
| 2026-11-14 | `.../lfw/resources.html` via the archive | HTTP 404 |
| 2026-11-14 | maintainers' published statements (the page's DISCLAIMER, the report) | no licence statement; see Class A |
| 2026-12-13 | live `http://vis-www.cs.umass.edu/lfw/` through the web tool | inaccessible; no live terms read |
| 2026-12-20 | live LFW page through the author’s web tool; archived snapshot through a parallel research check | inaccessible through those tools; no current live terms or archived text reverified |

**Citations required or requested**

- CelebA (required by project policy): Liu, Luo, Wang, Tang, "Deep Learning Face Attributes in the Wild", ICCV 2015.
- LFW (requested on the page and by the mirror), **both for deep-funneled LFW**:
  1. the original benchmark paper: Huang, Ramesh, Berg, Learned-Miller, "Labeled Faces in the Wild: A
     Database for Studying Face Recognition in Unconstrained Environments", University of
     Massachusetts Amherst Technical Report 07-49, October 2007;
  2. the deep-funneling paper: Huang, Mattar, Lee, Learned-Miller, "Learning to Align from Scratch",
     NIPS 2012. The owner's local copy is the Kaggle mirror's deep-funneled variant, so it needs both.

**What this means for the project (the conservative release gate)**

| Question | CelebA | LFW |
|---|---|---|
| Permission status | published agreement limits availability to non-commercial research; individual image rights and clearance for this project's particular use remain unverified | **permission-unverified** |
| Use here (local evaluation of recognition) | local evaluation; agreement scope is non-commercial research, but clearance for this particular use is not established | research evaluation only; no grant found |
| Redistribute, commit, publish, bundle in an installer | **No** | **No** (not permitted until authoritative evidence exists) |
| Commercial product or any commercial use of the images or derived data | **No** | **No** (not established; assumed no) |
| Images carry third-party rights | Yes (stated) | Yes (news photographs) |

Consequences: both stay under the Git-ignored `evaluation/datasets/`, are never committed, uploaded,
shipped or used to tune a shipped model. A shared or commercial release cannot use them, and a release
must not depend on numbers measured only on them without the owner accepting that. Their people may
also appear in the recogniser's training data (evaluation leakage). The owner's personal-development
and release restrictions in sections 1 and 11 are unchanged. Not decided: whether results measured on
them may be published (a question for the licence holders or a lawyer).

**What would change LFW's status:** a written statement from the LFW maintainers (University of
Massachusetts Amherst) or the live official page showing terms, kept here with its URL and date. Nothing
short of that: a mirror's licence field, an open download URL or the dataset's public availability grant
nothing.

### 10.4 Dataset artifact exclusion audit (2026-11-14)

Checks that no LFW or CelebA image, crop, embedding derived from dataset subjects or other prohibited
dataset asset is in the repository or in the installer's configuration (an installer itself was not
inspected, see the note after the table). Run from the repository root; counts only, no personal data.

| Check | Result |
|---|---|
| `git ls-files evaluation/datasets local-models LFW CelebA MyFaces \| wc -l` | 0 |
| `git ls-files` total / tracked images (`png jpg jpeg bmp webp gif`) | 959 files on `main` (960 with this PR's implementation entry) / 14 PNGs, all `desktop/src-tauri/icons/*` application icons (198,660 bytes in all); 0 JPEG, 0 other image types |
| `git ls-files` for `npy npz pkl onnx usearch db sqlite tgz zip` | 0 (no embeddings, indexes, databases, weights or archives) |
| `git ls-files` for names containing `lfw`, `celeba`, `myfaces` | only `docs/implementations/*.md` entries (text) |
| Whole history: `git log --all --name-only` for dataset paths and for `jpg jpeg bmp webp npy npz onnx usearch db sqlite` | only those same `docs/implementations/*.md` entries; no dataset path or dataset-type file was ever added. Images ever tracked: the 14 icons above and `frontend/public/favicon.svg` (a project asset; `git log --all` for `png gif svg ico` outside `desktop/src-tauri/icons/` finds only it) |
| `git check-ignore -v` on `evaluation/datasets/`, `local-models/`, `LFW/`, `CelebA/`, `MyFaces/` | all five matched by `.gitignore` lines 23, 30, 32, 33, 34 |
| Test fixtures (`tests/fixtures/`, `frontend/src/test/fixtures.ts`) | Python and TypeScript files only; no image files |
| Docs images | none tracked (the 14 PNGs above are the only images) |
| Installer bundle, by configuration (`desktop/src-tauri/tauri.conf.json`, `tauri.installer.conf.json`) | `bundle.resources` lists only the frozen backend, the LGPL FFmpeg runtime and `THIRD_PARTY_NOTICES.md`; icons are the 14 above |
| PyInstaller spec (`packaging/faceidentify-backend.spec`) | `datas` are `backend/alembic` plus alembic and onnxruntime package data; no `evaluation/`, dataset or model path; `packaging/build_installer.py` states face models are never included (decision R6) |

**Not checked directly:** no installer build output exists on this machine (no `build/` directory, no
`*-setup.exe` or `.msi` found in the repository tree; `desktop/src-tauri/target` holds only a debug
build), so the installer's contents are reasoned from the configuration above, not listed. Repeat the
listing on the first real installer build, before any release.

### 10.5 Release evidence dependency check (2026-12-21)

The owner reclassified #183 as a conditional public-release blocker: verify the candidate contains
no LFW or CelebA assets or derived data, no release claims use their results, and release approval
does not rely on their evaluation. If any condition is not met or cannot be verified, the issue
remains a blocker pending appropriate resolution. This project decision does not grant permission or
resolve separate model-weight and dependency licensing. No candidate or release claims were inspected.

**Recorded dependency exists.** The [automatic-acceptance analysis](../implementations/2026-10-15-enable-automatic-acceptance.md#the-analysis)
used LFW and CelebA gate results, alongside verified Commons results, in recommending the selected
threshold and margin. Its options compare headroom to LFW and measured performance on both datasets.
The [hard-negative record](../implementations/2026-10-15-m5-gate-hard-negatives.md#runs-2026-10-15)
used LFW as the look-alike pool for the Commons evaluation. The [M5 audit](../plans/M5_DOD_AUDIT.md)
records those runs among its gate evidence. These are historical decision inputs, not proof that a
future release must rely on them, and do not by themselves establish an infringement.

**Open before treating the condition as met:** identify the exact release candidate and approval
record; inspect its full payload and intended claims; document a release evaluation rationale that
stands independently of the two datasets, including a suitably sourced hard-negative assessment, or
obtain appropriate rights/advice for the intended use. The historical Commons set is not automatically
cleared for this purpose: its own provenance, image rights, labels, representativeness and use need
review. No new recognition evaluation, threshold or policy decision was made in this check.

## 11. Before any release: checklist

1. Choose the licence for our code and add `LICENSE`.
2. Replace or license the face models (section 2) and re-run the evaluation.
3. Resolve the NVIDIA redistribution question or ship CPU only.
4. Run the three inventory commands, review transitive packages, fill section 7.
5. Generate the third-party notices file for the installer.
6. Legal review of the biometric-privacy obligations for each target market.
7. Remove or relabel everything marked developer-only (the development profile, local weights,
   evaluation scripts).
8. Video: keep the LGPL FFmpeg build of section 4.1 (never the PyAV wheel's bundled one): ship its licence text, notices for the libraries linked in it, the build configuration and a source offer; re-read the licences listed there as not verified.

## Setup download client (2026-12-11)

HTTPX 0.28.1 is promoted from the development group into runtime dependencies to provide cancellable, bounded HTTPS downloads. Its installed package metadata declares BSD-3-Clause. Normal recognition and local model import remain offline; the packaged third-party notices inventory must include its runtime dependencies.

The separate sandbox test MCP uses the MCP Python SDK 2.3.0 (MIT), HTTPX 0.28.1
(BSD-3-Clause), and directly pins httpcore 1.0.9 (BSD-3-Clause) for its verified local
connections. Its development tests use pytest and pytest-asyncio. The MCP environment and its
transitive dependencies are recorded in `tools/faceidentify_mcp/uv.lock`; it is not shipped as part
of the desktop application.

## Installer CI archive inspection (2026-12-12)

The Windows runner uses its preinstalled [7-Zip](https://www.7-zip.org/) command-line tool to inspect a generated NSIS installer during the synthetic revision-upgrade test. It is a CI tool, not bundled with FaceIdentify. The publisher describes most code as GNU LGPL, with some BSD 3-clause parts and an unRAR restriction; review the actual tool licence and distribution obligations if it is ever redistributed.
