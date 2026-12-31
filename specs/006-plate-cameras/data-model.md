# Data Model: Plate Cameras (006)

All models live in the optional app `platecam`, migration `0001_initial`
(dependencies: `base`, `employee`, `biometric` — all core apps). Admin-facing models
extend `HorillaModel`; machine-written event rows extend `models.Model` like `EbknLog`.

## PlateCamera (`HorillaModel`, auditlog)

| Field | Type | Rules |
|---|---|---|
| `name` | Char(100) | required |
| `company_id` | FK `base.Company`, null, PROTECT | scoping |
| `mode` | `onvif` / `rtsp` / `http` | protocol to pull a snapshot |
| `address` | Char(500) | ONVIF device-service URL, RTSP URL, or HTTP snapshot URL |
| `username` | Char(100), blank | optional |
| `password` | Char(255), blank | optional; never rendered back, excluded from auditlog, never logged |
| `direction` | `in` / `out` / blank | the way it watches; blank = both or not set (migration `0003`) |
| `enabled` | Bool | disabled camera keeps history but captures nothing |
| `last_test_at` | DateTime, null | |
| `last_test_ok` | Bool, null | |
| `last_test_message` | Char(255), blank | readable outcome incl. plate reading or error |

`objects = HorillaCompanyManager()`. Auditlog excludes `password`, `last_test_*`.

## CameraPairing (`HorillaModel`, auditlog)

| Field | Type | Rules |
|---|---|---|
| `camera` | FK `PlateCamera`, CASCADE, related_name `pairings` | |
| `terminal` | FK `biometric.EbknTerminal`, CASCADE, related_name `plate_pairings` | FaceID terminal |
| `event_kind` | `any` / `recognition` / `arrival` / `departure` / `refused` | default `recognition` |
| `enabled` | Bool, default True | switched off stops captures |
| `window_start`, `window_end` | Time, null | optional daily active window (both or neither; wrap across midnight allowed) |
| `company_id` | FK `base.Company`, null, PROTECT | copied from `camera.company_id` on save |

Constraint: unique `(camera, terminal, event_kind)` (`platecam_pairing_unique`).
`objects = HorillaCompanyManager()`. Auditlog registered.

## PlateVehicle (`HorillaModel`, auditlog)

| Field | Type | Rules |
|---|---|---|
| `company_id` | FK `base.Company`, null, PROTECT | |
| `plate` | Char(32) | display form, cleaned on save |
| `plate_key` | Char(32), db_index | normalised (`A-Z0-9` only), computed on save |
| `employee` | FK `employee.Employee`, null, SET_NULL, related_name `plate_vehicles` | owner/driver |
| `note` | Char(200), blank | e.g. colour/model |
| `enabled` | Bool, default True | disabled vehicles do not match |

Constraint: unique `(company_id, plate_key)` (`platecam_vehicle_company_plate`); form
reports a clear duplicate message. `objects = HorillaCompanyManager()`. Auditlog.

## PlateOcrSettings (`HorillaModel`, auditlog, migration `0002`)

One row (`pk=1`) for the installation; without a row the environment settings apply.

| Field | Type | Rules |
|---|---|---|
| `detector` | Char(200), blank | library name or `*.onnx` in the model volume; blank = environment/default |
| `ocr_model` | Char(200), blank | the same; a file needs `name.yaml` beside it |
| `detection_confidence` | PositiveSmallInteger, default 40 | percent, 5–95 |
| `min_confidence` | PositiveSmallInteger, default 70 | percent, 1–100; below it a reading is "Low confidence" |
| `threads` | PositiveSmallInteger, default 4 | 1–32, capped to the CPUs present |

## PlateCapture (`models.Model`)

| Field | Type | Rules |
|---|---|---|
| `camera` | FK `PlateCamera`, null, SET_NULL, related_name `captures` | removed camera keeps row |
| `direction` | `in` / `out` / blank | copied from the camera when queued (migration `0003`) |
| `camera_name` | Char(100) | snapshot of the camera name for history |
| `company_id` | FK `base.Company`, null, PROTECT | copied from camera |
| `log` | FK `biometric.EbknLog`, null, SET_NULL, related_name `plate_captures` | the FaceID recognition |
| `terminal` | FK `biometric.EbknTerminal`, null, SET_NULL, related_name `plate_captures` | |
| `terminal_serial` | Char(100), blank | snapshot of the serial |
| `employee` | FK `employee.Employee`, null, SET_NULL, related_name `plate_captures` | from the log; synced when a terminal user is mapped |
| `event_kind` | Char(16) | `arrival` / `departure` / `refused` (computed from the log) |
| `event_at` | DateTime | recognition time (`log.punched_at`) |
| `state` | `queued` / `pulling` / `ocr_queued` / `ocr_running` / `saved` / `no_plate` / `ocr_unavailable` / `failed` / `skipped` | queue and result state machine |
| `image` | ImageField `platecam/captures/%Y/%m/`, null | original snapshot (JPEG) |
| `crop` | ImageField `platecam/crops/%Y/%m/`, null | plate crop from the OCR box |
| `plate_raw` | Char(64), blank | last OCR text as read |
| `plate` | Char(64), blank | current display plate (OCR or corrected) |
| `plate_key` | Char(64), blank | normalised current plate |
| `confidence` | Float, null | last OCR confidence |
| `ocr_model` | Char(100), blank | model version that produced the current plate |
| `low_confidence` | Bool, default False | below `HORILLA_PLATE_OCR_MIN_CONFIDENCE` |
| `several_plates` | Bool, default False | more than one plate found in the frame |
| `vehicle` | FK `PlateVehicle`, null, SET_NULL, related_name `captures` | matched registry vehicle (never set for low confidence) |
| `attempts` | PositiveSmallInt, default 0 | pull attempts (max 2) |
| `last_error` | Text, blank | failure/skip reason |
| `claimed_at` | DateTime, null | set on claim; stale recovery uses it |
| `pulled_at` | DateTime, null | snapshot saved |
| `finished_at` | DateTime, null | OCR/skip/failure end |
| `corrected_by` | FK User, null, SET_NULL, related_name `+` | last manual correction |
| `corrected_at` | DateTime, null | |
| `created_at` | DateTime, auto_now_add | retention cutoff |

Constraints/indexes: partial unique `(camera, log)` where `log IS NOT NULL`
(`platecam_capture_camera_log`); indexes `(state, event_at)`, `(company_id, event_at)`,
`(event_at)`. `objects = HorillaCompanyManager()`.

State machine:

```text
(trigger) ─ late ─> skipped
(trigger) ─ on time ─> queued ─ claim ─> pulling ─ good ─> ocr_queued ─ claim ─> ocr_running
                                         │ bad (attempts<2) ↺ queued
                                         │ bad (attempts=2) → failed
ocr_running ─ plate read ─> saved | no_plate (below threshold: saved + low_confidence)
ocr_running ─ OCR unavailable ─> ocr_unavailable
ocr_running ─ error ─> failed
saved/no_plate/failed/ocr_unavailable ─ Read again ─> ocr_queued
pulling/ocr_running older than 2 min ─ recover_stale ─> queued/ocr_queued (or failed)
```

## PlateReading (`models.Model`)

Append-only history of OCR readings and manual corrections for a capture.

| Field | Type | Rules |
|---|---|---|
| `capture` | FK `PlateCapture`, CASCADE, related_name `readings` | |
| `kind` | `ocr` / `manual` | |
| `plate` | Char(64), blank | text recorded |
| `plate_key` | Char(64), blank | normalised |
| `confidence` | Float, null | OCR only |
| `model_version` | Char(100), blank | OCR model version |
| `raw` | JSON `{}` | raw OCR result / flags |
| `by_user` | FK User, null, SET_NULL, related_name `+` | manual only |
| `at` | DateTime, auto_now_add | |

Ordering: `at`, `pk`.

## Relationships

```text
PlateCamera 1 ── * CameraPairing * ── 1 EbknTerminal
PlateCamera 1 ── * PlateCapture * ── 1 EbknLog (→ EbknTerminal, Employee)
PlateCapture 1 ── * PlateReading
PlateCapture * ── 1 PlateVehicle (matched by company + normalised plate)
PlateVehicle * ── 1 Employee
```

## Settings (horilla/settings/base.py, documented in .env.dist)

| Setting | Env | Default |
|---|---|---|
| `HORILLA_PLATE_CAPTURE_WINDOW` | same | `120` seconds |
| `HORILLA_PLATE_SNAPSHOT_TIMEOUT` | same | `5.0` seconds |
| `HORILLA_PLATE_WORKER_INTERVAL` | same | `1.0` second |
| `HORILLA_PLATE_OCR_MIN_CONFIDENCE` | same | `0.7` |
| `HORILLA_PLATE_RETENTION_DAYS` | same | `90` days |
| `HORILLA_PLATE_OCR_DETECTOR` | same | generic fast-alpr detector name |
| `HORILLA_PLATE_OCR_MODEL` | same | generic fast-alpr OCR model name |
| `HORILLA_PLATE_OCR_VERSION` | same | model name (production: VN fine-tuned version) |
