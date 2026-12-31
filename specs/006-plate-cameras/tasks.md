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
