# Live check: Plate cameras (006)

## Automated tests, 2026-12-31

- **Branch**: `006-plate-cameras`, from `develops` at `ee863fd36`.
- **`platecam` suite**: 70 tests, **OK**.

| Test file | What it covers |
|---|---|
| `test_captures` | plate clean/normalise; event kinds (arrival, departure, refused); pairing kinds; active/overnight windows; late-event skip; disabled camera/pairing; many-to-many pairings; duplicates; employee mapping sync; signal failure never breaks log storage |
| `test_registry` | vehicle plate normalisation, duplicate per company refused, match rules (low confidence/enabled/company), registry screens, permissions and company scoping, search |
| `test_snapshots` | JPEG/PNG normalisation, HTTP snapshot + digest→basic fallback, RTSP frame via fake OpenCV, ONVIF GetCapabilities→GetProfiles→GetSnapshotUri with WS-Security, SOAP fault, readable errors |
| `test_ocr` | ONNX adapter with a fake `fast_alpr`: highest confidence, several plates, box clipping, percent confidence, empty reading; missing package/model/inference → `OcrUnavailable`; model version |
| `test_worker` | pull saves JPEG and queues OCR; OCR saves plate/confidence/model/crop and matches vehicle; low-confidence flag and no match; several plates; no plate; OCR unavailable keeps photo; OCR error; retry once then failed; pull-before-OCR priority; exclusive claim; stale recovery |
| `test_views` | captures filters (date, employee, plate, camera, registry), detail, correction creates `PlateReading` + re-match, read again keeps history, add vehicle from capture, camera CRUD (password never rendered, blank keeps), test camera, pairing CRUD and validation, permissions, POST-only, company scoping |
| `test_media` | capture image and crop allowed to employee, reporting manager, `attendance.view_attendance`, `biometric.manage_access_control`; refused to colleague and `view_ebknlog` alone |
| `test_attendance` | plate capture HTML for an activity window, thumbnail + plate link, injected method, body row present/absent when module disabled |
| `test_retention` | retention deletes old captures + files, keeps new ones, logs and vehicles; setting respected; scheduler job registered with `platecam.` prefix; compose wiring (dev + prod worker service, models volume, skip release tasks) |
| `test_menu` | optional app registration, Vehicles menu and submenus, renders for permission holders only, disabled worker command idles |

- **Other suites** (with `platecam` installed): `biometric`, `base`, `attendance`, `horilla`
  — **1050 tests OK** (`/tmp/opencode/full-platecam-final.log`).
  - A first run found 10 templates (3 new in `platecam`, 7 older in `biometric`) whose
    `confirm('{% trans ... %}')` lacked `|escapejs`; all were fixed and
    `horilla.tests.test_translations_escaped_in_js` passes.
- **Module disabled**: `HORILLA_DISABLED_APPS=platecam python manage.py check` passes;
  `base.tests.test_demo_date_windows` and `horilla.tests.test_disabled_apps` pass
  (24 tests) with the module off; `platecam_worker --once` reports "platecam is
  disabled; nothing to do." and `run_scheduler --list` has no `platecam.*` job.
- **Commands**: `platecam_worker --once` in the running container prints
  `Processed 0 plate-capture job(s).`; `run_scheduler --list` shows
  `platecam.trim_plate_captures` (cron 02:45).
- **Gates**: ruff 0.16.5, Black 24.4.2 and isort 5.13.2 pass on the touched files;
  `makemigrations --check` shows only the pre-existing `whatsapp` drift.
- **Dependencies**: `pip install --dry-run` resolves `fast-alpr==0.4.0`,
  `fast-plate-ocr==1.1.0`, `open-image-models==0.6.0`, `onnxruntime==1.23.2`,
  `opencv-python-headless==4.12.0.88` on the image's Python 3.12.

## Convergence pass (Phase 6), 2026-12-31

Checking the code against the spec found gaps that the first test run could not show,
mostly because the fake `fast_alpr` module did not match the real library.

- **Real model run** in a freshly built image (`fast-alpr` 0.4.0, generic models, the
  library's sample photo): text `5AU5341`, confidence 0.9998, box found, 0.09 s per photo
  after a 4.2 s first load. The same files loaded as `vn-det.onnx` / `vn-ocr.onnx` +
  `vn-ocr.yaml` gave the same reading. Before the fix every reading had confidence 0 and
  no crop. Only this non-Vietnamese sample was read; it says nothing about accuracy on
  Vietnamese plates.
- **Dead RTSP address**: the pull gives up after the configured 2 s; its thread ends too.
- **Tests**: `platecam`, `biometric`, `attendance`, `base`, `horilla`: 1139 tests OK. With
  `HORILLA_DISABLED_APPS=platecam`: `manage.py check`, the worker command, and the
  terminal-page and disabled-app tests pass.
- **Gates**: ruff, Black and isort pass; `makemigrations --check` shows only the
  pre-existing `whatsapp` drift. No new migration.

## Vietnamese plate data (Phase 7), 2026-12-31

- **Data**: the owner pointed to `winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano`
  (Google Drive archives). The repository declares **no license**. Images, plate texts,
  scripts and the trained model stay outside this repo.
- **Cleaning**: 3188 plate crops, 906 of them European; 2242 fit a Vietnamese format.
  The 190 labels the generic model disagreed with were reviewed by eye: 90 corrected,
  33 unreadable ones dropped, 2209 kept. Split by plate text: train 1722, val 188,
  test 299, with no plate in two sets.
- **Detector** (val photos, IoU 0.5): `t-384` 173/188, `t-512` 188/188, `t-640` 188/188,
  `s-608` 186/188. `t-512` is now the default.
- **Whole chain on the 299 held-out full photos, exact plate**:

| Reader (with `t-512`) | All | Motorbike-style (two lines) | One line | Wrong at confidence >= 0.7 |
|---|---|---|---|---|
| generic `cct-s-v2` (default) | 287 (96.0%) | 228/240 | 59/59 | 6 of 290 |
| the same, fine-tuned 10 epochs | 289 (96.7%) | 230/240 | 59/59 | 6 of 294 |

- **Decision**: two photos of difference is noise, so the generic pair stays the default
  and the fine-tuned model is not shipped.
- **Limits**: labels were reviewed only where the generic model disagreed, which can
  favour it slightly. The photos come from few places and many have artificially extended
  borders. Plates in the dataset's `quandoi` (military) photos are found much less often:
  `t-512` 39/63, `t-384` 49/63 on the unmodified ones. A check at the real gate is
  still needed.

## Go-live (owner-gated, not done here)

1. **Vietnamese fine-tuned OCR model** (Q10): collect/approve real Vietnamese plate
   images, fine-tune the detector/OCR, validate on a held-out set (≥90% exact), place
   the artifacts in the `platecam_models` volume, set the three
   `HORILLA_PLATE_OCR_*` settings.
2. **Real hardware check** with an ONVIF/RTSP camera and a FaceID terminal:
   capture within 3 s of the event, plate reading within 15 s, attendance unaffected
   when the camera is unplugged, test action shows the reading.

## OCR settings (Phase 8, 2026-12-31)

- `platecam`: 102 tests OK. `biometric attendance base horilla horilla_crumbs`: 1055 OK.
  Module off: `check` clean, 31 tests OK.
- Running app: migration `0002` applied, page opens with the model files of the volume,
  the models load with the current settings.
- Speed on a Ryzen 7 5800H, 60 photos at 1080p, detection and reading: library default
  6.9 fps; 1 thread 10.3; 2 threads 15.5; 4 threads 20.4; 8 threads 15.8.

## Simulated end to end (2026-12-31)

A simulated FaceID terminal (`biometric.ebkn.simulator`) and two fake HTTP cameras against
the running stack, with held-out Vietnamese photos. Real cameras and a real terminal are
still to be checked.

- Arrival and departure: photo 0.1–0.6 s and plate 0.2–1.6 s after the event; the
  registered plate matched its employee, the unknown one was added from its capture.
- The same event twice: no second capture. An event 10 minutes old: skipped.
- One camera hanging: failed after 10.7 s with its reason; the other camera and attendance
  were not affected, the terminal was acknowledged in 62 ms.
- Worker stopped for 14 s: both photos were taken and read after it came back.

Captures list (Phase 9): one entry per recognition with the FaceID photo and both camera
photos, checked in the running app at 1440 px and 390 px. `platecam`: 106 tests OK. Seen
there: a "first in, last out" terminal does not report a direction, so its later
recognitions of the day are labelled "Arrival".

Direction (Phase 10), simulated in the running app: arrival "In"; departure by the same car
"Out"; own car leaving while a stranger stands in the other lane "Out"; two unknown vehicles
"Needs checking"; nobody in front of the cameras "Unknown". `platecam`: 115 tests OK.

## Simulated rush hour (2026-12-31, 30 minutes)

One simulated FaceID terminal, two fake lane cameras, 120 people with held-out Vietnamese
photos (100 registered), running stack on a Ryzen 7 5800H. 8, 20, 40 and 12 recognitions a
minute; the out camera hung in minutes 12–14, the worker was stopped for 45 s at minute 17.

- 602 recognitions, all acknowledged (p95 65 ms, max 160 ms) and applied; first in and last
  out right for all 120 people; 1204 captures, 12 repeated events made none extra.
- Without faults (521): photo p50 0.6 s, p95 1.1 s, max 3.8 s; plate p95 2.0 s, max 4.7 s;
  own plate read exactly 484 (92.9%), misread 31 (16 of them not flagged), direction right
  511, wrong 2, needs checking 8. Four photos, all at 40 a minute, showed the next vehicle.
- Camera hanging: its 37 captures failed with a reason; the other camera's photos took at
  most 6 s, and 2 showed a later vehicle.
- Worker stopped: 30 photos queued and taken within 49 s, but 9 of 29 showed a later vehicle,
  read with high confidence. **The 120 s capture window is too long for a busy lane.**
- Captures page p50 0.14 s, max 0.42 s. Worker 24% of one CPU on average, 340 MB at most.

## Rush hour again after Phase 11 (2026-12-31, 30 minutes)

Same load, people and faults as above, 602 recognitions.

| | Before | After |
|---|---|---|
| Photo p50 / p95 / max, no faults | 0.6 / 1.1 / 3.8 s | 0.31 / 0.44 / 3.07 s |
| Plate p95 / max, no faults | 2.0 / 4.7 s | 0.58 / 3.2 s |
| Own-lane photo showing another vehicle, all 602 | 15 | 0 |
| Own plate read exactly, no faults (521) | 484 (92.9%) | 493 (94.6%) |
| Misread, no faults (not flagged) | 31 (16) | 28 (14) |
| Way in/out wrong / needs checking, all | 13 / 8 | 2 / 7 |
| Own-lane photo missing, all | see above | 39 |

- All 602 acknowledged (p95 66 ms) and applied; first in and last out right for all 120.
- The missing photos are the price of never showing the next vehicle: 23 while the out
  camera hung, 16 while the worker was stopped.
- The two wrong ways also fall in the faults: the person's own lane had no photo or no
  plate, while the other lane had a vehicle.
- Captures page p50 0.14 s, max 0.69 s. Worker 25% of one CPU on average, 453 MB at most
  (340 MB before). Reading alone stays level at 397 MB over 600 photos. Half an
  hour idle later the worker was at 468 MB and level; `DEBUG=1` here also keeps a bounded
  query log. Watch the memory over a full day at the site.
- Part of the gain at 40 a minute comes from the simulator: in the first run its cameras
  chose the frame after their simulated delay, now before it, as a real camera does.
- Not covered: real cameras, real light and motion blur, a real network.
- Tests: `platecam biometric attendance base horilla horilla_crumbs` 1189 OK on a fresh
  database. Module off: `check` clean and the disabled-app tests pass. The notify test was
  a TransactionTestCase and emptied rows seeded by migrations in a kept test database; it
  is a TestCase now.
