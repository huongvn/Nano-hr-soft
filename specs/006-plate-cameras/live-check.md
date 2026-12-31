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

## Go-live (owner-gated, not done here)

1. **Vietnamese fine-tuned OCR model** (Q10): collect/approve real Vietnamese plate
   images, fine-tune the detector/OCR, validate on a held-out set (≥90% exact), place
   the artifacts in the `platecam_models` volume, set the three
   `HORILLA_PLATE_OCR_*` settings.
2. **Real hardware check** with an ONVIF/RTSP camera and a FaceID terminal:
   capture within 3 s of the event, plate reading within 15 s, attendance unaffected
   when the camera is unplugged, test action shows the reading.
