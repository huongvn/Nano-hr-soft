# Contract: Screens (006)

All screens:

- use the Canopi theme, the `{% btn %}` tag from `biometric/templatetags/device_ui.py`,
  and status pills (own `platecam/_status.html` for module states);
- make every write a POST, scoped to the user's companies, and record changes in the
  auditlog or a `PlateReading` row.

**Permissions**

- `view` = `attendance.view_attendance`;
- `manage` = `biometric.manage_access_control`;
- the menu and its screens appear for a user holding either; every write needs
  `manage`.

**Menu**: top-level **Vehicles** (`platecam/sidebar.py`) with submenus **Captures**
(`/platecam/captures/`), **Cameras** (`/platecam/cameras/`),
**Vehicle registry** (`/platecam/vehicles/`).

| Screen | Content and actions | Permission |
|---|---|---|
| **Captures** (`/platecam/captures/`) | One compact row per recognition: time, employee, terminal, **Direction** (In / Out / Needs checking / Unknown / Reading), then small photos side by side: FaceID snapshot (only with `attendance.view_attendance`), and each camera with its thumbnail (a zoom button enlarges it in a dialog, with a link to the original), name, plate (links to the capture), flags, state and vehicle, or the reason there is no photo. Filters: date from/to, employee, plate (partial), camera, registry match (any / matched / unknown / another person's vehicle); an entry matches when one of its photos does. 20 per page. | view |
| **Capture detail** (`/platecam/captures/<pk>/`) | Full snapshot (opens original), plate crop, plate text (or "No plate read"), confidence, OCR model version, flags (low confidence, several plates), state and reason, camera, terminal + serial, employee, event time, vehicle matched (owner + note) or "Unknown plate". **Readings** table: kind (OCR/manual), plate, confidence, model version, by whom, when. Actions: **Correct plate** form (plate input; save) and **Read again**; both for manage. When plate is non-empty and no vehicle: **Add to vehicle registry** (plate prefilled). Link back to capture list; link to attendance detail when the log has an employee? (list only the linked log id). | view; actions need manage |
| **Cameras** (`/platecam/cameras/`) | Table: name, company, mode, address, enabled pill, last test result/time, number of enabled pairings. **Add camera** form (name, company, mode, address, username, password, enabled). Link to camera page. | view; add needs manage |
| **Camera page** (`/platecam/cameras/<pk>/`) | Edit form (password blank keeps current; never shows it), **Save**, **Disable/Enable**, **Delete** (confirm; history stays), **Test camera** (shows answered/not + snapshot time + plate reading or "No plate read" + error reason, stored on the camera). **Pairings** table: FaceID terminal (serial + device name), event kind, active window, enabled pill; **Add pairing** form (terminal, kind, optional start/end window); per row **Enable/Disable** and **Delete**. | view; writes need manage |
| **OCR settings** (`/platecam/cameras/ocr/`, button on Cameras) | Form: plate detector, reading model (grouped: default / in the model folder / download on first use), detection confidence %, minimum reading confidence %, CPU threads. A model that cannot be loaded is refused with its reason. | manage |
| **Vehicle registry** (`/platecam/vehicles/`) | Table: plate, normalised key, employee owner, note, enabled pill, captures count. Search by plate/employee. **Add vehicle** form (plate, company, employee, note, enabled); **Edit**; **Enable/Disable**; **Delete**. Duplicate normalised plate in one company is refused with a message. | view; writes need manage |
| **Attendance detail** (002/004 extension) | New body row **Plate camera** beside **Recognition snapshot**: thumbnails (protected media URL, open full image) with plate text, flag marker and link to the capture page; no row when there are no captures. | attendance visibility |

## Readable texts

- **Capture states**: `queued` "Waiting for photo"; `pulling` "Taking photo";
  `ocr_queued` "Waiting for plate read"; `ocr_running` "Reading plate"; `saved`
  "Saved"; `no_plate` "No plate read"; `ocr_unavailable` "OCR unavailable"; `failed`
  "Failed"; `skipped` "Skipped".
- **Event kinds**: `any` "Any event"; `recognition` "Recognition (arrival or
  departure)"; `arrival` "Arrival"; `departure` "Departure"; `refused` "Refused".
- **Camera modes**: `http` "HTTP snapshot"; `rtsp` "RTSP"; `onvif` "ONVIF".
- **Skip reason** (late event): "The event is older than the capture window."
- **Flags**: low confidence "Low confidence"; several plates "Several plates in the
  photo".
- **Registry match**: matched = vehicle plate + owner; unknown = "Unknown plate" with
  the Add action; low confidence = "Low confidence — not matched" (no vehicle).
