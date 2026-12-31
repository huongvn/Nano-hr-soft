# Research: Plate Cameras (006)

## R1. App placement and optional-module mechanics

**Decision**: a new optional Django app `platecam` at the repository root.

- `OPTIONAL_APPS` gains `platecam`; `INSTALLED_APPS` keeps it enabled by default;
  `HORILLA_DISABLED_APPS=platecam` removes it (Django does not load its app config,
  URLs, signals, templates or scheduler job).
- `SIDEBARS` gains `"platecam"` (own top-level **Vehicles** menu).
- `platecam.apps.PlatecamConfig.ready()` appends `settings.APPS.append("platecam")`,
  adds `path("platecam/", include("platecam.urls"))` to `horilla.urls.urlpatterns`,
  registers auditlog models and media rules, and imports signals.
- `base/demo_data/inventory.py` gains `("platecam", "PlateCamera")` so
  `test_inventory_covers_every_sidebar_app` stays green.
- Outside callers never import `platecam` at module level: `biometric/attendance_ext.py`
  guards with `apps.is_installed("platecam")`; `base/management/commands/platecam_worker.py`
  imports the worker lazily behind the same check and idles when disabled.
- `run_scheduler._load_job_modules()` already imports every installed app's
  `scheduler.py` and `_drop_jobs_of_disabled_apps()` removes `platecam.*` jobs when the
  app is off.

**Alternatives considered**: put models inside `biometric` (rejected: user chose an
optional app with its own menu; keeps `biometric` install unchanged).

## R2. Trigger: where captures are born

**Decision**: `platecam/signals.py` listens to `post_save` of `biometric.EbknLog`.

- On `created=True`, find enabled `CameraPairing` rows for `log.terminal_id` whose
  camera is enabled and whose event kind matches; optionally the pairing's local time
  window must contain the log time (wrap-around windows supported).
- Event kind of a log:
  - `refused` when `biometric.ebkn.logs.is_attendance_action(log.action)` is false
    (VerifyFail, InvalidTZ, tamper, …);
  - otherwise direction from `biometric.ebkn.logs._direction(log, log.terminal.device)`:
    `arrival` for `in`, `departure` for `out`.
  - Pairing kinds: `any`, `recognition` (arrival or departure), `arrival`, `departure`,
    `refused`. A pairing matches `any` always, `recognition` for arrival/departure, or
    the exact kind.
- If `now - log.punched_at > HORILLA_PLATE_CAPTURE_WINDOW` (default 120 s), create the
  capture with `state="skipped"` and reason; a late replay never pulls a current photo.
- One row per (camera, log) enforced by a partial unique constraint; `get_or_create`
  makes duplicates harmless (FR-007).
- The whole receiver is wrapped in `try/except` + log: a capture problem NEVER breaks
  `store_log`/attendance (FR-006).

**Why a signal**: it keeps the optional app out of `biometric` code and works identically
for direct 002 terminals and 005 gateway children (both call `store_log`).

**Alternatives considered**: modifying `store_log` to call a hook (needs a hook list in
core `biometric`; signal is standard Django and already used for pushing employee sync).

## R3. Worker process and durable queue

**Decision**: a dedicated `platecam` worker container running the same image with
`python manage.py platecam_worker`.

- `PlateCapture.state`: `queued` (need snapshot) → `pulling` → `ocr_queued` →
  `ocr_running` → `saved` | `no_plate` | `ocr_unavailable` | `failed`; plus `skipped`.
  `PlateCapture.attempts` counts pull attempts (`MAX_PULL_ATTEMPTS = 2`), one retry.
- Claims use `transaction.atomic()` + `select_for_update(skip_locked=True)` on the
  oldest row; the update flips the state and increments attempts atomically, so two
  workers never take the same row (skip_locked makes scaling safe).
- **Priority**: claim a `queued` pull before any `ocr_queued` row. Snapshot pull has a
  short timeout (`HORILLA_PLATE_SNAPSHOT_TIMEOUT`, default 5 s); OCR runs after the
  photo is safe.
- `claimed_at` is set on every claim; `recover_stale()` at worker start (and each loop)
  returns rows in `pulling`/`ocr_running` older than 2 minutes to their queue state (or
  `failed` when attempts exhausted). Worker restart therefore loses nothing.
- Loop: `run_once()` processes at most one job, returns whether it did work;
  `run_forever()` loops with `HORILLA_PLATE_WORKER_INTERVAL` (default 1 s) and wakes
  quickly; management command supports `--once` (drain until idle then exit) for tests
  and demos.
- The command lives in `base/management/commands/platecam_worker.py` so the compose
  service is valid when `platecam` is disabled: it checks `apps.is_installed("platecam")`,
  logs once and sleeps until SIGTERM instead of crash-looping.

**Alternatives considered**: a job inside `run_scheduler` (rejected by owner Q8); running
OCR in the gateway event loop or web request (rejected: latency and memory).

## R4. Snapshot fetching (HTTP / RTSP / ONVIF)

**Decision**: `platecam/snapshots.py: fetch_snapshot(camera, timeout)` returns JPEG bytes.

- **`http`**: `GET camera.address` with timeout. With a username, try HTTP Digest auth;
  if the responder offers only Basic, retry with HTTP Basic. HTTP != 200 or too-large
  body (over 10 MB) is a `SnapshotError` with a readable message.
- **`rtsp`**: build the URL with `username:password@host` credentials if absent from
  the address, open with OpenCV `cv2.VideoCapture`, read one frame, encode JPEG; any
  failure is `SnapshotError("The camera did not return a frame.")`.
- **`onvif`**: minimal SOAP client (no `zeep`):
  1. `GetCapabilities` to the device service URL (`camera.address`), WS-Security
     `UsernameToken` with `PasswordDigest = Base64(SHA1(nonce + created + password))`;
  2. parse the Media `XAddr`;
  3. `GetProfiles` → first profile token;
  4. `GetSnapshotUri(ProfileToken)` → snapshot URI;
  5. GET that URI (HTTP Digest auth) → image bytes.
  Responses are parsed with `defusedxml`; namespace-agnostic local-name lookup.
- All results pass through `normalise_image(bytes)`: must decode as JPEG or PNG, is
  re-encoded to RGB JPEG; anything else raises `SnapshotError("The camera did not
  return an image.")`. This gives one stored format and rejects HTML error pages.
- Network and XML details are behind this one function; tests patch
  `platecam.worker.fetch_snapshot` (and `platecam.views.fetch_snapshot` for the camera
  test action) or `requests`/`cv2` for protocol-specific tests.

**Alternatives considered**: `onvif-zeep`/`python-onvif-zeep` (heavy, pulls SOAP stack
and wsdl downloads); `ffmpeg` CLI (new system package, process per grab).

## R5. OCR engine

**Decision**: ONNX ALPR pipeline in `platecam/ocr.py`, lazy import, CPU-only.

- Packages: `fast-alpr` (MIT) with `fast-plate-ocr` (MIT) and `open-image-models`
  (MIT) + `onnxruntime` (MIT) + `opencv-python-headless` (Apache-2.0). No PyTorch/TF.
  All pinned exact in `requirements.txt`.
- `recognize_image(image_path_or_bytes) -> OcrReading(text, confidence, box, several,
  model_version, raw)`:
  - loads the image to a BGR numpy array (PIL + numpy, so the adapter does not need
    cv2 just to decode);
  - constructs `ALPR(detector_model=settings.HORILLA_PLATE_OCR_DETECTOR or default,
    ocr_model=settings.HORILLA_PLATE_OCR_MODEL or default)` and calls `predict`;
  - handles the library's result objects defensively (attribute lookup for `ocr.text`,
    `ocr.confidence`, bbox), keeps the highest-confidence reading, sets `several` when
    more than one plate is found, and returns the box clipped to the image.
- `model_version()` = `settings.HORILLA_PLATE_OCR_VERSION` or the configured model name.
- Any missing package or model-load failure raises `OcrUnavailable` with a readable
  message; the worker records `ocr_unavailable` and keeps the photo (FR-023).
- Settings defaults are the generic global models (`yolo-v9-t-512-license-plate-end2end`,
  `cct-s-v2-global-model`, chosen on Vietnamese plates, see live-check.md) for development/demo only. Go-live requires a Vietnamese
  fine-tuned model placed in `HORILLA_PLATE_OCR_MODEL` / `HORILLA_PLATE_OCR_DETECTOR`
  (paths or names inside the `/app/models/platecam` volume) and `HORILLA_PLATE_OCR_VERSION`
  set to its version string (FR-022, Q10).
- A reading's confidence is that of its weakest character: a mean hides one wrong
  character.
- `HORILLA_PLATE_OCR_MIN_CONFIDENCE` (default 0.7): below it the capture is saved with
  `low_confidence=True`; several plates set `several_plates=True`. Registry matching
  is skipped for low confidence (FR-005, FR-011).

**Tests**: worker tests patch `platecam.worker.recognize_image`; adapter tests use a
fake `fast_alpr` module injected into `sys.modules` and a tiny in-memory image.

**Alternatives considered**: PaddleOCR (heavy, not plate-specific), Tesseract (poor on
plate crops), cloud OCR/LLM vision (privacy/network/cost) — rejected by owner Q7.

## R6. Plate text and registry matching

**Decision**: `platecam/plates.py`.

- `clean_plate(text)`: strip, collapse internal spaces, upper-case, keep letters/digits
  and the display separators (`-`, `.`, space) as typed; max 32 chars.
- `normalise_plate(text)`: upper-case and keep only `A-Z0-9` (drop spaces, `-`, `.`).
  This is the comparison key (`plate_key`) for `PlateVehicle` and `PlateCapture`.
- `PlateVehicle` unique per `(company_id, plate_key)`; form validation reports a clear
  duplicate message.
- `match_vehicle(capture)`: returns the company-scoped enabled `PlateVehicle` for the
  capture's `plate_key` only when the capture is not flagged `low_confidence` and has a
  plate key; manual correction clears `low_confidence` and re-matches.
- Capture stores both `plate` (display, as read/corrected) and `plate_key`
  (normalised).

## R7. Corrections, "Read again" and history

**Decision**: `PlateReading` rows (append-only) + fields on `PlateCapture`.

- OCR success: append `PlateReading(kind="ocr", plate, plate_key, confidence,
  model_version, raw)`; update capture's current plate fields, `ocr_model`, flags,
  state; match vehicle; save crop from the reading box.
- Manual correction (`POST`, manage permission): `CorrectionForm` requires a non-empty
  plate; append `PlateReading(kind="manual", plate, plate_key, by_user=request.user)`;
  update capture plate, `plate_key`, `low_confidence=False`, `corrected_by/at`,
  re-match vehicle; audited via readings and auditlog.
- "Read again" (`POST`, manage): only when the capture has an image; sets
  `state="ocr_queued"`, clears `last_error`; the worker appends a new `ocr` reading and
  updates the current values (old readings stay). If the new read fails, the previous
  plate stays and `last_error` says why.
- `corrected_by/at` are cleared when a new OCR reading becomes current.

## R8. Media protection and privacy

**Decision**: `platecam/media_rules.py` registers two path rules with
`base.media_access.register_path_rule`:

- `platecam/captures/` and `platecam/crops/`: find the `PlateCapture` by `image` /
  `crop` path; allow when the user is superuser, holds `attendance.view_attendance`,
  holds `biometric.manage_access_control`, is the capture's employee, or is that
  employee's reporting manager. `attendance.view_ebknlog` alone is not enough (mirrors
  002 snapshot rule).
- Camera passwords: `PlateCameraForm` renders a password input with no value on edit
  (blank keeps the current one); views never put it in messages/templates; auditlog
  registration for `PlateCamera` excludes `password` and the test fields; the snapshot
  fetch never logs URLs containing credentials.

## R9. Attendance detail integration

**Decision**: extend the existing 002 extension (`biometric/attendance_ext.py`) by
guarding on `apps.is_installed("platecam")`:

- add a `plate_captures_html` method to the injected `AttendanceActivity` that calls
  `platecam.attendance_ext.plate_captures_html(activity)`;
- add a second body row (`_("Plate camera")`, `"plate_captures_html"`, True) only when
  the app is installed.
- `platecam.attendance_ext.captures_for(activity)` selects captures whose `log` belongs
  to the activity's employee and falls within ±1 minute of `in_datetime`/`out_datetime`
  (same window as `snapshots_for`), ordered by event time; HTML shows thumbnail
  (protected media URL, opens full image), plate text, confidence/flag and link to the
  capture page. Empty when no captures (no empty row).

## R10. Retention job

**Decision**: `platecam/scheduler.py: trim_plate_captures`, registered with
`register_job(..., "cron", job_id="platecam.trim_plate_captures", hour=2, minute=45,
misfire_grace_time=3600*6)`.

- `HORILLA_PLATE_RETENTION_DAYS` (default 90, minimum 1): cutoff on `created_at`.
- Delete batches of 500 captures in `.entire()`; image/crop files are deleted first
  (also a `post_delete` receiver deletes files for manual deletes); recognition logs,
  attendance and vehicle registry stay.
- Returns the removed count (for tests/logging).

## R11. Screens, menu and permissions

**Decision**: top-level menu **Vehicles** (`platecam/sidebar.py`), submenus
**Captures**, **Cameras**, **Vehicle registry** (match prefixes `/platecam/...`).

- `VIEW = attendance.view_attendance`, `MANAGE = biometric.manage_access_control`.
- Menu and its submenus show when the user has VIEW or MANAGE.
- All list/detail screens use `any_permission_required([VIEW, MANAGE])`; every write
  uses `permission_required(MANAGE)` + POST.
- Company scoping via `HorillaCompanyManager` (`company_id` on camera, pairing, vehicle,
  capture); forms limit companies/terminals/employees to the user's companies.
- Camera page: edit form, Test button (runs `fetch_snapshot` + `recognize_image` with
  short timeout, stores `last_test_at/ok/message`, never stores the test image), pairing
  list + add form (terminal, event kind, optional window), enable/disable/delete.
- Capture list: filters date range, employee, plate (partial on normalised key or
  display), camera, registry match (`matched` / `unknown`); pagination 50.
- Capture detail: image + crop, plate, confidence, model, flags, state, camera,
  terminal, employee, vehicle, readings history, correction form (manage), Read again
  (manage), Add vehicle from capture when plate is unknown (manage).
- Vehicles page: list with search, add/edit/toggle/delete; duplicate normalised plate
  within a company refused.

## R12. Testing and deployment

**Decision**:

- Tests in `platecam/tests/` use temp `MEDIA_ROOT`, fixed dates, patch
  `platecam.worker.fetch_snapshot`/`recognize_image` and `platecam.views` equivalents;
  Postgres `select_for_update(skip_locked)` works on the test DB (same as existing
  tests). Worker tested via `run_once()`/`--once`, not a subprocess.
- Media rules tested through `protected_media` (or rule function) like
  `test_ebkn_face_photo_access`.
- Deployment wiring test parses `docker-compose.yml` / `.prod.yml` (same loader as
  `base/tests/test_scheduling.py`) and asserts the `platecam` service runs
  `platecam_worker`, skips release tasks, mounts media, and prod has env + no ports.
- Compose: dev `platecam` service (same pattern as scheduler/ebkn, command
  `python manage.py platecam_worker`, `HORILLA_SKIP_RELEASE_TASKS=1`, `restart:
  unless-stopped`, healthcheck disabled, volumes `.:/app`, `media`, `platecam_models`);
  prod overlay mirrors scheduler's env (`env_file: .env`, `!override`, no ports,
  `deploy.replicas: 1`); named volume `platecam_models` added; `web` also mounts
  `platecam_models` for the camera Test button.
- Requirements pinned exact; `.env.dist` documents the new settings; CHANGELOG entry
  with upgrade steps and the fine-tune go-live note.

## R13 — Lowest delay from recognition to photo (rush-hour findings, 2026-12-31)

- **Wake-up: PostgreSQL `NOTIFY`**, sent in the transaction that queues the capture, so it
  arrives exactly at commit and adds no service. The Redis wake-up of 002 was not reused
  here: with Redis down its one-second connect timeout would sit in front of the
  terminal's acknowledgement (SC-003). Polling remains the fallback.
- **Maximum delay (3 s) counts from the server's receipt**, not from the terminal's clock,
  which may be minutes off. For the age of the event itself, the clock error known from
  KeepAlive is taken off; without it the old 120 s window applies.
- **At most two photos at a time per camera**, eight pull threads: one hanging camera
  leaves six.
- **Kept connections**: one HTTP session per camera (keeps the digest nonce and the TLS
  connection), the ONVIF snapshot address, and one open RTSP stream per paired RTSP camera
  in the worker, because opening a stream costs one to three seconds.
