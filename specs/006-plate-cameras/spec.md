# Feature Specification: Plate Cameras — Vehicle Plate Photos from FaceID Events

**Feature Branch**: `006-plate-cameras`

**Created**: 2026-12-31

**Status**: Draft — owner answered the open questions on 2026-12-31; PRD awaiting
approval. **No code until the owner approves.**

**Input**: User description: "Viết thêm 1 module lưu lại ảnh từ các camera nhìn vào
biển số xe và đọc được biển số; có phần ghép xem camera đó sẽ dùng event chụp từ
FaceID nào."

## Context

At a building or company gate there are:

- **FaceID terminals** (the EBKN terminals of 002, directly connected or behind a Canopi
  Gateway of 005), which already report each recognition and apply attendance;
- **plate cameras** (ONVIF / RTSP cameras) mounted to look at vehicle license plates.
  The cameras only provide video/snapshots; they do not have to read plates themselves.

**What this feature adds**: an optional module that, when a set of FaceID events
happens, pulls a snapshot from the camera(s) paired with those events, reads the
license plate from the photo, keeps the photo and plate linked to the recognition, and
keeps a vehicle registry that maps each plate to an employee.

- a **plate camera** is registered in the app;
- an administrator **pairs** a camera with a **FaceID event**, meaning a FaceID
  terminal plus the kind of event (for example: an arrival on the main-gate FaceID
  terminal). Pairing is many-to-many: a camera can serve several events/terminals and
  an event can use several cameras;
- when that FaceID event happens, the app **pulls** a snapshot from each paired camera,
  runs its own **license-plate OCR** on it (in a dedicated background worker, with an
  ONNX plate-detection + plate-reading pipeline whose model is fine-tuned for
  Vietnamese plates before go-live), and saves the photo and plate text linked to that
  recognition and employee;
- a **vehicle registry** links a plate to an employee (the driver); a capture whose
  plate is in the registry shows the owner, and a capture with an unknown plate is
  flagged so it can be added to the registry;
- users with the right permission see the plate photo with the recognition/attendance
  detail and in a filterable list.

**Why linking matters**: a FaceID recognition says *who* entered; the plate camera says
*which vehicle* they came in. Storing them together is what makes the pair useful for
security and attendance checks.

## Clarifications

### Session 2026-12-31 (owner, before the PRD is approved)

- **Q1 — How a camera delivers its photo and plate** → **Pull; the app takes the photo
  itself and the app runs OCR.** Cameras are ONVIF/RTSP cameras that provide video or
  snapshots; the app does not rely on the camera reading plates.
- **Q2 — What a "FaceID event" means in the pairing** → **FaceID terminal + event
  kind** (recognition, arrival, departure, refused), optionally limited to an active
  time window. Not just the terminal alone.
- **Q3 — Scope and who may see it** → **Add the vehicle registry**: a vehicle/plate
  list linked to employees, and the capture shows the driver/owner when the plate is
  in the registry. Viewing captures stays with the attendance viewing rules; a
  separate restricted permission is not required.
- **Q4 — Where the module lives** → **Optional app with its own menu** (can be switched
  off by `HORILLA_DISABLED_APPS`; when off, its data stays).
- **Q5 — Camera ↔ event relationship** → **Many-to-many** (one camera serves several
  events/terminals; one event uses several cameras).
- **Q6 — Camera brand/interface** → **Generic ONVIF/RTSP** (no vendor SDK dependency).

### Session 2026-12-31 (owner): OCR follow-up

- **Q7 — OCR engine** → **ONNX ALPR stack** (`fast-alpr` + `fast-plate-ocr` +
  `onnxruntime`, with a plate detector): plate detection + reading on CPU, no
  PyTorch/TensorFlow, MIT-licensed packages, swappable behind an internal interface.
- **Q8 — Where OCR runs** → **A dedicated worker container** (same image, its own
  command/service), separate from web, the FaceID gateway and the scheduler. Snapshot
  pull is near-immediate; OCR may finish afterwards.
- **Q9 — Wrong or missing plate** → **Allow manual correction and "Read again"**: an
  authorised user can correct the plate on a capture (recorded with who and when, then
  re-matched with the vehicle registry) and can re-run OCR on the stored photo.
- **Q10 — Vietnamese accuracy** → **Fine-tune a Vietnamese plate model before
  go-live.** The generic global model is only for development/demo; production requires
  a model fine-tuned and validated on Vietnamese plates (held-out real images) before
  the feature is rolled out.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Register plate cameras and pair them with FaceID events (Priority: P1)

An administrator opens the module's own screen (own menu), adds a plate camera (name,
company, ONVIF/RTSP address and access details), and pairs it with FaceID events: which
FaceID terminal and which kind of event (recognition, arrival, departure, refused),
optionally limited to an active time window. One camera can be paired with several
events, and one event can use several cameras. Each pairing can be switched off. The
administrator can test a camera and see whether it answers and, when a snapshot is
returned, a test photo and its plate reading.

**Why this priority**: nothing is captured until cameras exist and are paired with
events.

**Independent Test**: add a camera, pair it with two FaceID events on two terminals,
check the pairings are listed from both the camera and the terminal side, and run a
camera test against a stubbed ONVIF/RTSP source.

**Acceptance Scenarios**:

1. **Given** an administrator with the managing permission, **When** they add a plate
   camera, **Then** it is listed with its name, company, address/interface and state
   (enabled/disabled, last test result).
2. **Given** a camera and a FaceID terminal, **When** the administrator pairs them and
   picks the event kind (and optional active window), **Then** the pairing is saved
   and recorded in the change history with who did it and when.
3. **Given** a camera paired with an event, **When** the administrator disables that
   pairing or the camera, **Then** later FaceID events do not capture from it.
4. **Given** the same camera, **When** the administrator pairs it with a second event
   or a second camera with the same event, **Then** both pairings exist (many-to-many).
5. **Given** a camera, **When** the administrator tests it, **Then** the app shows
   whether the camera answered, the snapshot time, and the plate reading (or "no plate
   read") from the test photo.
6. **Given** a view-only user, **When** they open the module's screens, **Then** they
   see cameras and pairings but cannot add, edit, pair, disable or test.
7. **Given** cameras of another company, **When** a user of this company opens the
   screen, **Then** the other company's cameras and captures are hidden.

---

### User Story 2 - Pull a photo and read the plate when the FaceID event happens (Priority: P1)

An employee arrives at the gate and the FaceID terminal recognises them. For each
camera paired with that terminal and event kind, the app pulls a snapshot, reads the
plate from it, and saves photo + plate text + time linked to the recognition and
employee. The face recognition, its acknowledgement and attendance must not wait for
the camera or the OCR: if the camera is slow/offline or OCR finds no plate, attendance
is still recorded and the capture is marked failed or "no plate read" with a reason.

**Why this priority**: the paired capture is the product of the feature.

**Independent Test**: with a simulated FaceID recognition on a paired terminal and a
stubbed camera snapshot, trigger the event; the capture (photo, plate, time, camera,
employee) is stored and linked to the recognition. Repeat with camera offline and with
an image with no plate: attendance is still recorded and the failures are listed.

**Acceptance Scenarios**:

1. **Given** a camera paired with a FaceID terminal's arrival event, **When** a
   recognition matching that event happens for an enrolled employee, **Then** the app
   pulls the camera's snapshot, stores it, reads the plate, and links the capture to
   that recognition and employee.
2. **Given** a recognition that matches no pairing (for example a departure on a
   terminal paired only for arrivals), **When** it happens, **Then** no snapshot is
   requested.
3. **Given** the camera does not answer within the timeout, **When** the recognition
   arrives, **Then** attendance and the recognition are saved normally, and a capture
   failure with its reason is recorded; the recognition is not blocked.
4. **Given** the snapshot has no readable plate, **When** OCR runs, **Then** the photo
   is stored with an empty/flagged plate and state "no plate read".
5. **Given** two cameras paired to the same event, **When** the event happens, **Then**
   each camera produces its own capture linked to the same recognition.
6. **Given** the same FaceID recognition is delivered twice, **When** the second copy
   is processed, **Then** only one capture per camera is linked.
7. **Given** a FaceID terminal behind a Canopi Gateway was offline and replays old
   recognitions later, **When** an old recognition arrives after the capture window,
   **Then** the app does not pull a current photo for it (a current photo would be the
   wrong vehicle); the skip is recorded with its reason.
8. **Given** OCR reads a plate with low confidence, **When** the capture is saved,
   **Then** the photo and the reading are kept but flagged "low confidence" and are not
   treated as a certain registry match.
9. **Given** more than one plate candidate appears in the snapshot, **When** OCR runs,
   **Then** the highest-confidence reading is stored and the capture is flagged
   "several plates" for a human check.

---

### User Story 3 - Vehicle registry: which employee drives which plate (Priority: P2)

An administrator keeps a list of vehicles: plate number, the employee who drives it,
and an optional note (for example "White Vios"). The list can be searched and edited.
When a capture's plate matches a registry vehicle (ignoring case, spaces and
separators), the capture shows the vehicle and its employee. When the plate is not in
the registry, the capture says so, and the administrator can add that vehicle to the
registry from the capture in one step.

**Why this priority**: the plate number is useful when it points to a known driver; the
capture flow works without it, so it follows the first two stories.

**Independent Test**: add a vehicle with a plate and owner; create a capture with the
same plate in a different spacing/case; the capture shows the owner. Add a capture with
an unknown plate; it is flagged and can be added to the registry.

**Acceptance Scenarios**:

1. **Given** an administrator with the managing permission, **When** they add a
   vehicle (plate, employee owner, optional note), **Then** it is listed and recorded
   in the change history.
2. **Given** a vehicle in the registry, **When** a capture's plate matches it after
   normalisation (case, spaces, separators), **Then** the capture shows the vehicle
   and its employee owner.
3. **Given** a capture whose plate is not in the registry, **When** it is shown, **Then**
   it is marked as an unknown plate, and an administrator can add it to the registry
   from there with the plate prefilled.
4. **Given** a vehicle is removed or its owner deactivated, **When** old captures are
   shown, **Then** the historical plate text stays and the link shows the owner as
   removed/inactive without breaking the capture.
5. **Given** two vehicles with the same normalised plate in one company, **When** the
   administrator tries to save the second, **Then** the save is refused with a clear
   message.
6. **Given** another company's vehicles, **When** a user of this company opens the
   registry, **Then** they are hidden.

---

### User Story 4 - See the plate photo with the recognition and in a list (Priority: P2)

A security officer or HR user opens an attendance/recognition record and sees the plate
photo, plate number, vehicle owner (if known), time and camera name beside the
terminal's own snapshot. They can also open the module's list of captures and filter by
date range, employee, plate (partial match), camera and vehicle-registry match, and open
a capture to see the full image and details.

**Why this priority**: the captured data is only useful if it can be checked after the
fact. It depends on US1–US3.

**Independent Test**: after captures exist, open the recognition/attendance detail and
the capture list; the images and plates are shown; filters narrow the list correctly.

**Acceptance Scenarios**:

1. **Given** a stored capture linked to a recognition, **When** a user allowed to see
   that employee's attendance opens the attendance detail, **Then** the plate photo,
   plate text, time, camera and vehicle owner (if known) are shown beside the
   terminal's own snapshot.
2. **Given** several captures, **When** the user filters by date range, employee, plate
   text or camera, **Then** only matching captures show.
3. **Given** a capture, **When** the user opens it, **Then** the full image, plate text,
   camera, time, vehicle (if matched) and the linked employee/recognition show.
4. **Given** a user without the required permission, **When** they request a capture
   image or its detail, **Then** it is refused, including direct file requests.
5. **Given** a capture with a wrong or missing plate, **When** an authorised user
   corrects the plate, **Then** the correction is saved with who and when, the vehicle
   registry match is recomputed, and the original OCR reading stays visible.
6. **Given** a stored capture, **When** an authorised user chooses "Read again", **Then**
   OCR runs again on the stored photo, the new reading and model version are recorded,
   and the user sees the new result next to the old one.

---

7. **Given** a recognition photographed by several cameras, **When** the list is
   opened, **Then** it is one entry showing the terminal's FaceID photo and every
   camera's photo side by side, each with its plate or the reason there is no photo;
   a filter that matches one of the photos still shows the whole entry. (Owner
   request, 2026-12-31.)

8. **Given** each camera declares the way it watches (in, out, or both/not set),
   **When** a recognition is listed, **Then** a Direction column says **In** or **Out**
   from the camera that read a plate. When cameras of both ways read one, the vehicle
   registered to the recognised employee decides, else **Needs checking**; with no plate
   it is **Unknown**; while photos are still being read it is **Reading**. (Owner
   request, 2026-12-31: one FaceID terminal serves both lanes and reports no way.)

9. **Given** a capture whose vehicle belongs to another employee than the recognised one,
   **When** it is shown, **Then** it says so, and the list can be filtered for such
   captures: the photo may show the next person's vehicle, or a borrowed one.

### User Story 5 - Old captures do not pile up forever (Priority: P3)

A scheduled job deletes captures and their image files older than the retention period,
while recognition, attendance and the vehicle registry stay.

**Why this priority**: storage and privacy hygiene; the feature works without it for a
while.

**Independent Test**: with a fixed date, run the job with captures older and newer than
the retention period; only the old captures and their files are removed.

**Acceptance Scenarios**:

1. **Given** captures older than the retention period, **When** the job runs, **Then**
   their rows and image files are removed and younger captures remain.
2. **Given** the retention setting changes, **When** the job next runs, **Then** the
   new period is used.

### User Story 6 - Set up plate reading from the Cameras screen (Priority: P2)

An administrator opens **OCR settings** from the Cameras screen and chooses the plate
detector, the reading model, both confidence limits and the CPU threads, without
editing `.env` or restarting a service. (Owner request, 2026-12-31.)

**Why this priority**: tuning at the real gate needs several tries; it depends on US1.

**Independent Test**: save another confidence limit; the next capture is flagged by the
new limit while the worker keeps running.

**Acceptance Scenarios**:

1. **Given** nothing was saved yet, **When** the page opens, **Then** it shows the
   values in use (environment settings, else built-in defaults).
2. **Given** model files in the model volume, **When** the page opens, **Then** they are
   offered as offline choices, apart from library models that need a download.
3. **Given** a chosen model cannot be loaded, **When** the administrator saves, **Then**
   nothing changes and the reason is shown.
4. **Given** new settings are saved, **When** the worker reads the next photo, **Then**
   it uses them without a restart; earlier captures keep their reading and flag.
5. **Given** a user without the managing permission, **When** they open or post the
   page, **Then** it is refused and the button is not shown.

### Edge Cases

- **A chosen model file disappears later**: captures become "OCR unavailable" with the
  reason, and the settings page still opens and marks the file as missing.

- **Camera offline or slow at the event.** Attendance and the recognition ack are
  never delayed or lost; the capture is marked failed with a readable reason. One
  bounded retry is allowed, then it stays failed.
- **Late or replayed FaceID events.** A recognition older than the capture window
  (default 2 minutes, configurable) never pulls a current photo, because that photo
  would show the wrong vehicle. The skip is recorded with its reason.
- **No plate in the frame, dirty plate, poor light.** The photo is still saved with an
  empty or low-confidence plate and marked "no plate read"; it does not fail the event.
- **Duplicate delivery/replay** of a recognition never produces a second capture for
  the same camera and event.
- **Camera credentials** are never shown back to users, logged, or exported.
- **A camera paired with an event but in another company** cannot be used; pairings and
  cameras are company-scoped.
- **A camera or pairing is deleted/disabled.** Old captures stay with the camera name
  as text; it no longer captures. Deleting a FaceID terminal keeps captures as history.
- **Unmatched FaceID user** (employee not mapped on the terminal): the capture is still
  stored and linked to the recognition, without an employee until mapping is fixed.
- **Vehicle registry owner removed/deactivated**: captures keep the plate text; the
  owner shows as removed/inactive.
- **Image storage or OCR failure**: the capture is marked failed with a reason; the
  recognition is unaffected. The photo is kept when it was already pulled.
- **OCR worker restarts or is down**: queued work stays in the database and resumes when
  the worker is back; nothing already captured is lost. A capture waiting too long is
  reported as delayed/failed with its reason.
- **OCR model missing or fails to load**: the photo is still stored and the capture is
  marked "OCR unavailable" with the reason; no attendance impact.
- **Manual correction and re-read**: the original OCR reading is never destroyed; the
  latest corrected/read plate is what matches the registry, and each change keeps who,
  when and (for re-reads) which model version produced it.
- **Model change**: captures made with an older model keep the model version they were
  read with; the version is visible on the capture.
- **Active time window** on a pairing: events outside the window do not capture.
- **The module is switched off**: its menu, routes and scheduled job disappear; its
  tables and files stay.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Authorised users MUST be able to add, edit, enable/disable and delete
  plate cameras, each with a name, company, ONVIF/RTSP address and access details, and
  to disable a camera without deleting its history.
- **FR-002**: Authorised users MUST be able to pair a camera with a FaceID event:
  FaceID terminal + event kind (recognition, arrival, departure, refused), optionally
  limited to an active time window. Pairing is many-to-many; each pairing can be
  switched off.
- **FR-003**: Camera, pairing and vehicle-registry changes MUST be recorded in the
  change history with who did it and when.
- **FR-004**: When a paired FaceID event happens, the system MUST pull a snapshot from
  each paired camera (ONVIF snapshot or RTSP frame) and save the photo, its capture
  time, the camera and the linked recognition; it MUST NOT depend on the camera
  reading plates itself.
- **FR-005**: The system MUST read the license plate from the pulled photo inside the
  app (its own OCR: plate detection then text reading, ONNX pipeline on CPU), and store
  the plate text (or an explicit "no plate read"), confidence and the OCR model version
  together with the capture. Readings below the confidence threshold MUST be flagged
  "low confidence" and not count as a certain registry match; when several plates are
  found, the highest-confidence reading is kept and the capture is flagged for review.
- **FR-006**: Pulling the photo and OCR MUST NOT block or delay the FaceID recognition,
  its acknowledgement, or attendance. A camera/OCR failure MUST leave attendance
  unchanged and be recorded with a readable reason.
- **FR-007**: The system MUST capture at most once per camera and FaceID recognition,
  even when the recognition is delivered again or replayed.
- **FR-008**: A FaceID recognition older than the capture window MUST NOT pull a
  current photo; the skip MUST be recorded with its reason. The age of an event MUST
  allow for the terminal's clock error when that is known. A photo that cannot be
  requested within the maximum delay (default 3 seconds, configurable) after the app
  received the event MUST be skipped too: in a busy lane it shows the next vehicle.
- **FR-009**: Authorised users MUST be able to test a camera and see whether it
  answered, the snapshot time and the plate reading from the test photo (or "no plate
  read").
- **FR-010**: Authorised users MUST be able to manage a vehicle registry: plate
  number, employee owner, optional note, enabled/disabled state; plates are unique per
  company after normalisation.
- **FR-011**: When a capture's plate matches a registry vehicle after normalisation
  (case, spaces, separators), the capture MUST show the vehicle and its owner. An
  unknown plate MUST be flagged and able to be added to the registry from the capture
  with the plate prefilled.
- **FR-012**: Users allowed to see the employee's attendance MUST see the linked plate
  photo, plate text, time, camera and matched vehicle owner on the
  attendance/recognition detail, beside the terminal's recognition snapshot, and MUST
  be able to open the full image.
- **FR-013**: The system MUST provide a filterable list of captures: date range,
  employee, plate text (partial match), camera and registry match; company-scoped. The list MUST
  show one entry per recognition with the FaceID photo and all its camera photos.
- **FR-014**: Capture image files MUST be served only to users who may see that
  capture, including through the file path (no public media bypass).
- **FR-015**: Managing cameras, pairings and the vehicle registry MUST require the
  managing permission; viewing captures and the registry MUST require the attendance
  viewing permission (attendance snapshot visibility rules apply). All queries and
  actions MUST respect company scoping.
- **FR-016**: Captures and their image files older than the retention period MUST be
  removed by a scheduled job; recognition, attendance and the vehicle registry stay.
  The period MUST be configurable (default 90 days).
- **FR-017**: Camera access credentials MUST NOT be shown back to users, logged, or
  included in exported data.
- **FR-018**: The module MUST be an optional module with its own menu: switching it off
  removes its menus, routes and scheduled job without breaking the rest of the app, and
  keeps its tables and files.
- **FR-019**: Plate text MUST be stored as read (trimmed) with the capture time; a
  capture with no readable plate MUST be stored and clearly marked. Both the original
  snapshot and a plate crop are kept with the capture.
- **FR-020**: Snapshot pulling and OCR MUST run in a dedicated background worker,
  separate from web requests and from the FaceID gateway process, through a durable
  queue: work survives worker restarts, snapshot pulling is prioritised over OCR, and
  OCR concurrency is bounded. The queue and worker MUST work with the module switched
  off (nothing queued or running) and MUST NOT depend on the scheduler process.
- **FR-021**: Authorised users MUST be able to correct the plate on a capture (recorded
  with who and when; the registry match is recomputed; the original OCR reading is
  kept) and to run OCR again on the stored photo ("Read again"), keeping the old and
  new readings and the model version of each.
- **FR-022** (replaced by `008-plate-accuracy`): Before go-live, the production OCR model MUST be fine-tuned for
  Vietnamese license plates and validated on a held-out set of real Vietnamese plate
  images; the generic global model is used only for development/demo. The app MUST
  expose which model version read each capture, and model files MUST be supplied as
  versioned artifacts (not committed to the source tree or stored in the database).
- **FR-023**: When OCR is unavailable (model missing, worker down, engine error), the
  snapshot MUST still be saved and the capture MUST show the failure with its reason;
  a later "Read again" can fill the plate.
- **FR-024**: Users with the managing permission MUST be able to view and change the
  plate detector, reading model, detection and reading confidence limits and CPU
  threads from the Cameras screen. Saved values override the environment settings, apply
  to the whole installation (the worker is shared by all companies), take effect without
  a restart, are recorded in the change history, and are refused with a reason when the
  chosen model cannot be loaded.
- **FR-025**: A camera MUST be able to declare the way it watches (in / out / both or not
  set). The system MUST derive and show a recognition's direction from the plates its
  cameras read, as in US4/AC8. Captures keep the way their camera had at the time.
  Attendance MUST NOT change because of it.
- **FR-026**: Taking the photo and reading the plate MUST start as soon as the event is
  stored, without waiting for a polling interval; polling stays as the fallback. A
  camera that hangs MUST NOT take the capacity other cameras need. Connections to cameras
  (HTTP session, ONVIF snapshot address, RTSP stream) MUST be kept ready between events.

### Key Entities *(include if data involved)*

- **Plate camera**: a camera looking at a license-plate lane. Has a name, company,
  ONVIF/RTSP address and access details, enabled state, last test time and result.
- **Camera pairing**: links a plate camera to a FaceID event (FaceID terminal + event
  kind, optional active time window), with enabled state and change history.
  Many-to-many between cameras and FaceID events.
- **Plate capture**: one photo from one camera for one FaceID event. Has the original
  snapshot and plate crop files, plate text (or "no plate read"), confidence, OCR
  model version, flags (low confidence, several plates), capture time, camera, linked
  recognition log, employee when known, matched vehicle when the plate is in the
  registry, state (saved / no plate read / OCR unavailable / failed / skipped with
  reason), the raw OCR result, and the history of corrections and re-reads (who, when,
  old and new value, model version).
- **Vehicle**: a registry entry: plate number (normalised unique per company), employee
  owner, optional note, enabled state; change history.
- **FaceID event**: a recognition reported by a FaceID terminal (002 directly or behind
  a 005 gateway), already stored as an EBKN log with its attendance result.

## Success Criteria *(mandatory)*

- **SC-001**: An administrator can register a camera and pair it with a FaceID event in
  under 2 minutes per camera without technical help.
- **SC-002**: When the camera answers, at least 95% of paired FaceID events have their
  snapshot pulled and saved within 3 seconds of the event (when the worker is up), and
  the plate reading follows within 15 seconds of the event.
- **SC-002a**: With a camera answering within 0.4 seconds at 40 events a minute, 95% of photos
  are requested within 0.2 seconds and saved within 1 second of the event, and 95% of
  plates are read within 1.5 seconds; no photo is requested later than the maximum delay.
- **SC-003**: Attendance and recognition acknowledgement are never delayed or failed by
  a camera that is offline, slow or returning errors (0 lost recognitions in tests with
  an offline camera).
- **SC-004** (replaced by `008-plate-accuracy`, SC-001): Before go-live, the fine-tuned Vietnamese model reads at least 90% of a
  held-out set of real Vietnamese plate images exactly (normalised), and clear vehicle
  plates at the gate read correctly in live checks; a model version is recorded on
  every capture.
- **SC-005**: Every saved capture is visible on its recognition detail and in the
  filterable list with employee, plate, camera and time; 0 captures from another
  company appear in a company-scoped list.
- **SC-006**: A capture image is refused to a user without the viewing permission,
  including by direct file request.
- **SC-007**: The retention job removes 100% of captures and files older than the
  configured period and leaves younger ones untouched.

## Assumptions

- Cameras are generic ONVIF/RTSP cameras that provide snapshots/frames; the app
  performs license-plate OCR itself (ONNX plate-detection + plate-reading pipeline on
  CPU, MIT-licensed components), without relying on camera-side ANPR and without an
  external cloud OCR service.
- OCR and snapshot pulling run in a dedicated worker container built from the same
  image, with a durable database queue; snapshot pulling is prioritised over OCR.
- Before go-live the OCR model is fine-tuned for Vietnamese license plates on real
  plate data and validated on a held-out set; the owner supplies or approves the
  training images, and the fine-tuned model is a versioned artifact deployed beside
  the worker (not in the source tree or database).
- The default confidence threshold is 0.7 (configurable); an original snapshot plus a
  plate crop are kept per capture; the capture window stays 2 minutes.
- The app already has FaceID recognitions with employee and attendance (002/004/005);
  this feature builds on them and does not change attendance rules.
- The module is optional (`HORILLA_DISABLED_APPS`) with its own menu; when switched
  off, its tables and files stay.
- Default retention is 90 days, matching the recognition snapshot retention.
- One photo per camera per FaceID event; many-to-many camera ↔ event pairing.
- Viewing captures follows attendance snapshot visibility (employee, reporting manager,
  holders of `attendance.view_attendance`); managing cameras, pairings and vehicles
  needs the managing permission (`biometric.manage_access_control`); correcting a
  plate and "Read again" need the managing permission.
- A simulated/stubbed camera source and a stubbed OCR engine are used for automated
  tests; a small real-photo set is used for model validation before go-live.
