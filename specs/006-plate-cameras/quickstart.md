# Quickstart: Plate Cameras (006)

## 1. Prerequisites

- Stack: `docker compose up -d` (web at http://localhost:8000). After pulling this
  feature, rebuild the image for the new Python packages and start the new `platecam`
  worker service (or `docker compose up -d platecam`).
- A user who may view attendance (`attendance.view_attendance`) and/or manage
  (`biometric.manage_access_control`).
- A camera reachable from the containers: ONVIF device-service URL, RTSP URL, or HTTP
  snapshot URL (with username/password if needed).
- OCR model artifacts are mounted at `/app/models/platecam` (named volume
  `platecam_models`) or configured with absolute paths; without a model the worker
  saves photos and marks captures "OCR unavailable" (retry with **Read again** later).

## 2. Automated tests

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test platecam --keepdb
```

They use a stubbed snapshot fetch and a stubbed OCR engine, a temp media root and fixed
dates; cover triggers/event kinds/late skips/dedupe, protocol snapshot parsing
(HTTP/RTSP/ONVIF with fakes), the OCR adapter, the worker states and retries, registry
matching, correction/re-read history, screens/permissions/company scoping, media rules,
retention, the menu and the compose wiring.

## 3. Run the worker

```bash
docker compose up -d platecam
# or locally, once, draining the queue then exiting:
docker exec -w /app nano-hr-soft-web-1 python manage.py platecam_worker --once
```

`--once` processes every claimable capture (pulls first, then OCR); without it the
worker polls every `HORILLA_PLATE_WORKER_INTERVAL` seconds. When
`HORILLA_DISABLED_APPS=platecam` the service logs that the module is off and idles
until stopped (no crash loop).

## 4. Demo with a camera (or a stub)

1. Open **Vehicles → Cameras** and add a camera (mode + address + credentials if any).
2. Press **Test camera**: it shows answered/not, snapshot time, and the plate reading
   (or "No plate read").
3. On the camera page, add a pairing: choose the FaceID terminal and the event kind
   (for example `arrival`), optionally a time window.
4. Send a recognition on that FaceID terminal (simulator or real terminal). The
   **Captures** list gets a row; once the worker runs it shows the photo, the plate and
   the state.
5. Open the attendance detail of that recognition: the **Plate camera** section shows
   the thumbnail and plate.
6. **Vehicles → Vehicle registry**: add the plate linked to the employee; re-open the
   capture and confirm the owner is shown. Try a plate not in the registry: it is
   flagged **Unknown plate**; add it from the capture.
7. Open the capture detail: correct the plate (**Correct plate**) and press **Read
   again**; the readings table keeps both entries with who/when/model version.
8. Clean up: delete the test camera, pairings, vehicles and captures.

## 5. Go-live checklist (before production)

1. **Vietnamese fine-tuned OCR model** (owner Q10): fine-tune the detector/OCR on real
   Vietnamese plate images, validate on a held-out set (≥90% exact on clear plates),
   and place the artifacts in the `platecam_models` volume; set
   `HORILLA_PLATE_OCR_DETECTOR`, `HORILLA_PLATE_OCR_MODEL` and
   `HORILLA_PLATE_OCR_VERSION` in `.env`.
   File layout (names are relative to `/app/models/platecam`): the detector is a
   YOLOv9 `.onnx` with one "License Plate" class; the OCR model is `<name>.onnx` with its
   `fast-plate-ocr` config beside it as `<name>.yaml`. For example
   `HORILLA_PLATE_OCR_DETECTOR=vn-det.onnx`, `HORILLA_PLATE_OCR_MODEL=vn-ocr.onnx`.
2. Confirm `.env`: `HORILLA_PLATE_CAPTURE_WINDOW`, `HORILLA_PLATE_SNAPSHOT_TIMEOUT`,
   `HORILLA_PLATE_OCR_MIN_CONFIDENCE`, `HORILLA_PLATE_RETENTION_DAYS`,
   `HORILLA_PLATE_WORKER_INTERVAL`.
3. Run `migrate` (`platecam 0001`), restart `web`/`scheduler`/`ebkn`, start `platecam`.
4. Live check with a real camera and terminal: capture within 3 s, reading within 15 s,
   attendance unaffected when the camera is unplugged; record the result in
   `live-check.md`.
