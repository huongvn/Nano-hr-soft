# Implementation Plan: Plate Cameras — Vehicle Plate Photos from FaceID Events

**Branch**: `006-plate-cameras` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/006-plate-cameras/spec.md`

## Summary

A new optional app, `platecam`, adds an own **Vehicles** menu with cameras, pairings,
captures and a vehicle registry. It reuses the FaceID recognitions of 002/005 through a
Django `post_save` signal on `EbknLog` — no import from `biometric` into the optional
app's caller.

- **Trigger**: when a recognition log is stored, every enabled pairing whose FaceID
  terminal and event kind match the log creates a `PlateCapture`. Old/replayed logs
  (older than the capture window) are recorded as `skipped`. Duplicate deliveries never
  create a second capture.
- **Capture and OCR** run in a **dedicated worker container** (`platecam_worker`,
  same image): a durable queue in `PlateCapture`; the worker claims `queued` captures
  (snapshot pull) first, then `ocr_queued` ones. Pulls are near-immediate; OCR runs
  after and never holds up attendance or the gateway.
- **Snapshot** is pulled from the camera by protocol: HTTP(S) snapshot (digest/basic
  auth), RTSP frame (OpenCV), or ONVIF (`GetCapabilities` → `GetProfiles` →
  `GetSnapshotUri` → GET) with WS-Security. Photos are stored as JPEG on the existing
  media volume, protected by a registered media-access rule.
- **OCR** uses an ONNX ALPR pipeline (`fast-alpr` detector + `fast-plate-ocr` +
  `onnxruntime` + `opencv-python-headless`), CPU-only, lazy-loaded, behind an internal
  `recognize_image()` interface. Settings select the detector/model and version; model
  files live in a versioned volume (`/app/models/platecam`), not in the repo. Confidence
  below the threshold flags the capture; several plates pick the highest reading.
- **Vehicle registry** (`PlateVehicle`) maps a normalised plate to an employee; captures
  match automatically, an unknown plate is flagged and can be added from the capture.
- **Corrections and "Read again"** are recorded as `PlateReading` history rows (who,
  when, model version, old/new value); the registry match is recomputed.
- **Display**: capture list with filters; capture detail; thumbnails on the attendance
  activity detail beside the terminal snapshot (guarded extension in
  `biometric/attendance_ext.py`).
- **Retention**: nightly scheduler job deletes captures and their files older than
  `HORILLA_PLATE_RETENTION_DAYS`.
- **Go-live gate**: the production model is fine-tuned on Vietnamese plates and
  validated on a held-out set before rollout (Q10); generic models are dev/demo only.

- **OCR settings (US6, FR-024)**: a single `PlateOcrSettings` row (migration
  `platecam 0002`) edited at `/platecam/cameras/ocr/`. `ocr.current_config()` merges the
  row over the environment settings; web and worker read it for every photo, and the
  loaded model is replaced when the configuration changes. CPU threads default to 4:
  measured 20 fps against 7 fps with the library default on an 8-core CPU.
  Constitution: optional app only (I), tests first (II), manage permission + POST +
  auditlog (III; no `company_id` because one worker serves every company), additive
  migration (IV), theme classes (V) — PASS.

## Technical Context

**Language/Version**: Python 3.12, Django 5.2

**Primary Dependencies**:

- existing: `requests`, `Pillow`, `numpy`, `defusedxml`, `django-auditlog`, Canopi theme;
- new (pinned exact, license-compatible MIT/Apache-2.0):
  `fast-alpr==0.4.0`, `fast-plate-ocr==1.1.0`, `open-image-models==0.6.0`,
  `onnxruntime` (CPU), `opencv-python-headless`.

**Storage**: PostgreSQL 16 (4 new models, migration `platecam 0001`); media files on
the existing `/app/media` volume under `platecam/captures/`, `platecam/crops/`;
OCR model artifacts on `/app/models/platecam` (named volume `platecam_models`).

**Testing**: Django `TestCase` with a stubbed snapshot function and stubbed OCR
engine (deterministic, fixed dates, temp `MEDIA_ROOT`). A small fake `fast_alpr`
module tests the adapter mapping; real model validation runs before go-live.

**Target Platform**: Linux containers: `web`, `scheduler`, `ebkn`, new `platecam`
worker service, db, redis; nginx unchanged (media still through `protected_media`).

**Project Type**: Django monolith, new app `platecam` (optional module).

**Performance Goals**:

- snapshot pulled and saved within 3 s of a FaceID event when the worker is up
  (SC-002);
- plate reading within 15 s of the event (SC-002);
- worker loop polls every `HORILLA_PLATE_WORKER_INTERVAL` (default 1 s).

**Constraints**:

- attendance and FaceID acknowledgement never wait for camera/OCR (SC-003);
- one capture per (camera, recognition) (FR-007);
- events older than `HORILLA_PLATE_CAPTURE_WINDOW` (default 120 s) are skipped, never
  photographed late (FR-008);
- module switchable off with `HORILLA_DISABLED_APPS`; data and files stay (FR-018);
- camera credentials never echoed, logged or exported (FR-017);
- no public media bypass for capture files (FR-014).

**Scale/Scope**:

- about 10 cameras, 2–4 paired events per gate, ≤ a few captures per minute at peak;
- one new optional app (`platecam`), 1 migration, 5 model/screen pages, 1 worker
  service, 1 scheduler job, new settings in `.env.dist`.

## Constitution Check

*GATE: must pass before Phase 0 research; re-checked after Phase 1 design.*

Constitution v1.1.0.

| Principle | How this feature complies | Status |
|---|---|---|
| I. Optional Modules Stay Optional | `platecam` is added to `OPTIONAL_APPS`, `INSTALLED_APPS` and `SIDEBARS`. Nothing outside imports it at module level: `biometric/attendance_ext.py` guards its import with `apps.is_installed("platecam")`; the worker management command lives in `base` (core) and guards the delegate so a disabled install simply idles; `run_scheduler` drops `platecam.*` jobs when off; Django signals only load when the app is installed. | PASS |
| II. Tested Change | Every story has tests written first: triggers/event kinds/late skip/dedupe, protocol snapshot stubs, OCR adapter and worker states, registry matching/correction/re-read, screens/permissions/company scoping, media rules, retention. Deterministic (fixed dates, temp media, stubbed camera/OCR). Existing suites stay green. | PASS |
| III. Scoped and Secure by Default | Models with `company_id` use `HorillaCompanyManager`; views use `login_required`, `any_permission_required`/`permission_required`, POST for every write; capture media prefixes register a `base.media_access` rule; camera passwords never rendered/logged and excluded from auditlog; `run_scheduler`/worker use `.entire()` only for queue claims. | PASS |
| IV. Data and Upgrade Safety | New app migration `platecam 0001` depends only on `base`/`employee`/`biometric` core migrations. Disabling the module drops/alters nothing. Upgrade steps in CHANGELOG Added (migrate, rebuild image for new deps, start `platecam` worker, mount model volume, `.env.dist` settings). No Breaking for existing installs. | PASS |
| V. Conventions and Quality Gates | `HorillaModel` for admin-facing camera/pairing/vehicle; plain model for capture/reading like `EbknLog`/`LiftEvent`; views mirror `cgw_views.py`; templates use Canopi theme classes and `{% btn %}`; ruff/Black/isort on touched files; CHANGELOG under Unreleased. | PASS |
| Constraint: background jobs | Retention job registered via `horilla.scheduling.register_job` in `platecam/scheduler.py`; the OCR worker is its own container command, not started at import. | PASS |
| Workflow | Branch `006-plate-cameras` from `develops`; PR to `develops` only. | PASS |

**Post-design re-check**: PASS. The only cross-cutting edits are guarded hooks in
`biometric/attendance_ext.py`, `horilla/settings/base.py`, `horilla_crumbs`,
`base/demo_data/inventory.py` and compose files.

## Project Structure

### Documentation (this feature)

```text
specs/006-plate-cameras/
├── spec.md
├── plan.md                 # this file
├── research.md             # R1–R12
├── data-model.md
├── contracts/
│   └── ui.md               # screens, permissions, readable texts
├── quickstart.md           # tests, worker demo, go-live checklist
├── checklists/requirements.md
└── tasks.md                # /speckit-tasks
```

### Source Code (repository root)

```text
platecam/                       # new optional app
├── __init__.py
├── apps.py                     # URLs, auditlog, media rule, signals, scheduler
├── models.py                   # PlateCamera, CameraPairing, PlateVehicle,
│                               #   PlateCapture, PlateReading
├── plates.py                   # plate clean/normalise, event-kind classification,
│                               #   vehicle matching
├── snapshots.py                # HTTP / RTSP / ONVIF snapshot fetch + JPEG normalise
├── ocr.py                      # ONNX ALPR adapter (fast-alpr), OcrReading, OcrUnavailable
├── worker.py                   # claim/process pull + OCR, stale recovery, run_once/forever
├── signals.py                  # EbknLog post_save → captures; BiometricEmployees sync;
│                               #   delete files on capture delete
├── media_rules.py              # protected media rule for capture files
├── scheduler.py                # trim_plate_captures job
├── forms.py                    # CameraForm, PairingForm, VehicleForm, CorrectionForm
├── views.py                    # captures, capture detail/correct/reread, cameras CRUD/test,
│                               #   pairings, vehicle registry
├── urls.py
├── sidebar.py                  # top-level Vehicles menu
├── attendance_ext.py           # captures HTML for attendance detail
├── migrations/0001_initial.py
├── templates/platecam/         # captures, capture, cameras, camera, vehicles, _status
└── tests/                      # test_captures, test_worker, test_snapshots, test_ocr,
                                #   test_views, test_registry, test_retention, test_menu

base/management/commands/platecam_worker.py   # guarded worker command (safe when disabled)
biometric/attendance_ext.py                  # guarded plate-capture body row
horilla/settings/base.py                     # app in INSTALLED_APPS/OPTIONAL_APPS/SIDEBARS + settings
horilla_crumbs/context_processors.py         # crumb names
base/demo_data/inventory.py                  # sidebar inventory entry
requirements.txt, .env.dist, CHANGELOG.md
docker-compose.yml, docker-compose.prod.yml  # platecam service + models volume
```

**Structure Decision**: new optional Django app at repository root (`platecam`), same
pattern as `biometric`/`report`; registration in `AppConfig.ready()` appends its URL
include only when installed; worker container runs the same image with a dedicated
command.
