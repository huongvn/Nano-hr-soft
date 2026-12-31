---
description: "Task list for the Plate Cameras module (006)"
---

# Tasks: Plate Cameras — Vehicle Plate Photos from FaceID Events

**Input**: `specs/006-plate-cameras/` (`spec.md`, `plan.md`, `research.md`,
`data-model.md`, `contracts/ui.md`, `quickstart.md`).

**Conventions**:

- Tests first for each story; deterministic (fixed dates, temp `MEDIA_ROOT`, stubbed
  snapshot/OCR).
- Tests: `docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 python manage.py test platecam --keepdb --noinput`
- Gates: `uvx ruff@0.16.5 check ...`, `uvx --from black==24.4.2 black ...`,
  `uvx --from isort==5.13.2 isort --profile black ...` on touched files.
- Commit only when the owner asks; branch `006-plate-cameras`, merge to `develops`.

## Phase 1: Setup

- [X] T001 Create the optional app `platecam` (`__init__.py`, `apps.py`), register it
  in `INSTALLED_APPS`, `OPTIONAL_APPS`, `SIDEBARS`, `base/demo_data/inventory.py`, and
  add the settings + `.env.dist` variables.
- [X] T002 Create the models (`PlateCamera`, `CameraPairing`, `PlateVehicle`,
  `PlateCapture`, `PlateReading`) and migration `platecam 0001`; register auditlog
  (password and test fields excluded) and `HorillaCompanyManager`.

## Phase 2: Core logic (US2 trigger + US3 registry)

- [X] T003 Write `platecam/tests/test_captures.py` first: event-kind classification,
  pairing match (`any`/`recognition`/`arrival`/`departure`/`refused`), windows (incl.
  wrap past midnight), disabled camera/pairing, late-event skip reason, duplicate log
  never creates twice, many-to-many pairings, no pairing means no capture, receiver
  failure never breaks log storage, employee sync when a terminal user is mapped.
- [X] T004 Implement `platecam/plates.py` (clean/normalise, event kind, window check,
  vehicle matching) and `platecam/signals.py` (`EbknLog` post_save, `BiometricEmployees`
  sync, delete files on capture delete).
- [X] T005 Write `platecam/tests/test_registry.py` first: `PlateVehicle` normalisation,
  duplicate plate per company refused, toggle/delete history, registry screen
  permissions/scoping/search, matching on capture (not matched when low confidence,
  re-matched after correction), add-from-capture prefill.
- [X] T006 Implement vehicle registry in models/forms/views/templates/urls.

## Phase 3: Snapshot + OCR + worker (US1 camera test + US2 capture)

- [X] T007 Write `platecam/tests/test_snapshots.py` first: HTTP snapshot (200, non-200,
  non-image, digest→basic fallback), RTSP frame (fake `cv2`), ONVIF
  `GetCapabilities`→`GetProfiles`→`GetSnapshotUri`→GET (SOAP fixture, WS-Security
  header), JPEG normalisation (PNG→JPEG, HTML refused), timeout/connection errors
  readable.
- [X] T008 Implement `platecam/snapshots.py`.
- [X] T009 Write `platecam/tests/test_ocr.py` first: adapter using a fake `fast_alpr`
  module (highest confidence, `several`, box clipping, empty result), missing
  package/model → `OcrUnavailable`, confidence threshold flag, model version.
- [X] T010 Implement `platecam/ocr.py`.
- [X] T011 Write `platecam/tests/test_worker.py` first: pull saves JPEG into
  `platecam/captures/`, state → `ocr_queued`; OCR success saves plate/confidence/model
  + crop, matches vehicle, low-confidence/skip-match, several plates; no plate →
  `no_plate`; OCR unavailable → `ocr_unavailable` with photo kept; pull failure retries
  once then `failed`; pull before OCR priority; claim exclusive; stale recovery;
  delete files; `--once` drains queue.
- [X] T012 Implement `platecam/worker.py`, the guarded
  `base/management/commands/platecam_worker.py` (`--once`, SIGTERM), and the
  `platecam` service in `docker-compose.yml` / `docker-compose.prod.yml` + named volume
  `platecam_models`.

## Phase 4: Screens, menu, media, attendance, retention

- [X] T013 Write `platecam/tests/test_views.py` first: menu + submenus and permissions;
  captures list filters (date, employee, plate, camera, registry match) + pagination +
  company scoping; capture detail; correction creates `PlateReading`, clears low
  confidence, re-matches, audit; Read again requeues; manage-only writes and POST-only;
  camera CRUD (password never rendered, blank keeps, test action result stored, test
  patches fetch/OCR), pairing CRUD; view-only user has no write actions.
- [X] T014 Implement views, forms, URLs and templates (`captures`, `capture`, `cameras`,
  `camera`, `vehicles`, `_status`), sidebar `platecam/sidebar.py`, crumb names.
- [X] T015 Write `platecam/tests/test_media.py` first: protected media allows
  employee/manager/`attendance.view_attendance`/`biometric.manage_access_control` and
  refuses `view_ebknlog` alone and strangers, for image and crop.
- [X] T016 Implement `platecam/media_rules.py` and register in `apps.ready()`.
- [X] T017 Write `platecam/tests/test_attendance.py` first: attendance detail shows the
  Plate camera row with capture image/plate link; no row when none; guarded when
  platecam is not installed (simulate via patch).
- [X] T018 Implement `platecam/attendance_ext.py` and the guarded hook in
  `biometric/attendance_ext.py`.
- [X] T019 Write `platecam/tests/test_retention.py` first: job deletes old captures +
  files, keeps newer, respects setting, keeps logs/vehicles; scheduler job registered
  and removed when disabled; compose wiring test.
- [X] T020 Implement `platecam/scheduler.py` and register the job.

## Phase 5: Polish & gates

- [X] T021 Update `requirements.txt` (pinned fast-alpr/fast-plate-ocr/open-image-models/
  onnxruntime/opencv-python-headless), CHANGELOG Added + upgrade steps.
- [X] T022 Run ruff/Black/isort on touched files; run `platecam` tests, `biometric`,
  `attendance`, `base`, `horilla` tests; `manage.py check`; `makemigrations --check`.
- [X] T023 Write `live-check.md` with the automated evidence and demo result; mark
  tasks done. (Real-model fine-tune + hardware live check remain owner-gated.)

## Phase 6: Convergence

Tests first for each task; every new test must fail without its change.

- [X] T024 CRITICAL Read the real `fast-alpr` 0.4.0 result in `platecam/ocr.py`:
  per-character confidence list and `detection.bounding_box`; make the fake module in
  `test_ocr.py` mirror the library's classes per FR-005, FR-019 (contradicts)
- [X] T025 CRITICAL Skip a queued capture in `platecam/worker.py` when its event is
  older than the capture window at pull time (worker was down, retry) per FR-008
  (contradicts)
- [X] T026 Use the Media service `XAddr`, not the first one, in `platecam/snapshots.py`
  per FR-004 (contradicts)
- [X] T027 Load fine-tuned detector/OCR `.onnx` files from the `platecam_models` volume
  in `platecam/ocr.py`; document the file layout per FR-022 (missing)
- [X] T028 Run snapshot pulls in parallel and apart from the single OCR loop in
  `platecam/worker.py`; give RTSP its own open/read timeouts per FR-020, SC-002 (partial)
- [X] T029 Move credentials out of the camera address, mask secrets in displayed
  addresses, keep raw errors out of messages per FR-017 (partial)
- [X] T030 Re-match existing captures when a registry vehicle is added, edited or
  enabled per FR-011 (partial)
- [X] T031 Search the registry by employee and stop a symbol-only search matching every
  vehicle; show inactive/removed owners, "Low confidence — not matched" and readable
  event names per contracts/ui.md, US3/AC4, FR-005 (partial)
- [X] T032 List a FaceID terminal's paired cameras on its page, guarded for a disabled
  module per US1 independent test, Constitution I (missing)
- [X] T033 Show captures that wait too long as delayed, with the reason per spec Edge
  Cases (worker down) (missing)
- [X] T034 Gates, suites, a real-model run in a freshly built image, CHANGELOG and
  `live-check.md` per plan: Polish (partial)

## Phase 7: Vietnamese plate data (owner supplied the dataset on 2026-12-31)

- [X] T035 Measure the generic models on held-out Vietnamese plates with reviewed labels
  and make the best pair the default in `platecam/ocr.py` per FR-022, SC-004 (partial)
- [X] T036 Take the weakest character as the reading's confidence, so one unsure
  character flags the plate "Low confidence" per FR-005 (partial)
- [X] T037 Fine-tune the OCR model on the cleaned training set, compare it with the
  generic model on the same held-out set, and keep it only if it is better per FR-022
- [X] T038 Record data, method, results and limits in `live-check.md` per SC-004

## Phase 8: OCR settings on the Cameras screen (US6, FR-024; owner request 2026-12-31)

Tests first for each task.

- [X] T039 Model `PlateOcrSettings`, migration `0002`, auditlog in `platecam/models.py`,
  `platecam/apps.py`
- [X] T040 `current_config()` in `platecam/ocr.py`: saved values over environment
  settings, threads and detection confidence passed to the engine, model replaced on
  change; `platecam/worker.py` uses the saved reading limit
- [X] T041 `OcrSettingsForm`, view, URL, template, button, crumb: choices from the model
  volume, load check before saving, permissions
- [X] T042 Gates, suites, module off, check in the running app, CHANGELOG, `.env.dist`

## Phase 9: All photos of a recognition together (US4/AC7, FR-013; owner request 2026-12-31)

- [X] T043 Tests first, then group `captures` in `platecam/views.py` and
  `captures.html` by recognition with the FaceID photo and every camera's photo
- [X] T044 Gates, suite, check in the running app with the simulated gate, CHANGELOG

- [X] T045 Compact rows with small photos; a zoom button on each photo opens it large in
  a dialog (`captures.html`, `_photo.html`; test first) per FR-013 (owner request)

## Phase 10: Direction from the cameras (US4/AC8, FR-025; owner request 2026-12-31)

Tests first for each task.

- [X] T046 `direction` on `PlateCamera` and `PlateCapture`, migration `0003`, camera form;
  `signals.py` copies it
- [X] T047 `event_direction()` in `platecam/plates.py`; Direction column in
  `captures.html` and row in `capture.html`
- [X] T048 Gates, suites, check in the running app with the simulated gate, CHANGELOG

## Phase 11: Lowest delay, no wrong vehicle (FR-008, FR-026, US4/AC9, SC-002a; 2026-12-31)

Tests first for each task.

- [X] T049 `platecam/wake.py`: `NOTIFY` when work is queued, listener in the worker; OCR
  starts right after its photo; model loaded at start; database connections kept
- [X] T050 Maximum delay and clock-corrected event age in `signals.py` / `worker.py`; no
  retry once it is over, the camera's own reason stays
- [X] T051 At most two photos at a time per camera, eight pull threads
- [X] T052 Kept HTTP sessions, ONVIF address and RTSP streams in `snapshots.py` /
  `platecam/streams.py`
- [X] T053 Another person's vehicle: marker and filter
- [X] T054 Gates, suites, a real RTSP stream, the 30-minute rush hour again, CHANGELOG
