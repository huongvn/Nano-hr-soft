# Feature Specification: Plates the System Accepts Are 99% Right

**Feature Branch**: `008-plate-accuracy`

**Created**: 2026-12-31

**Status**: Approved by the owner on 2026-12-31.

**Input**: User description: "Cần model phải chính xác 99%." The owner agreed on 2026-12-31
that this means: of the plates the system accepts by itself, 99% are right; the ones it is
not sure of go to a person.

**Builds on**: `006-plate-cameras`

## Why

Today one model reads one photo. On 299 Vietnamese photos never used for training it reads
287 right (96.0%), and it is sure of itself in 6 of the 12 it gets wrong. In the simulated rush
hour, 31 of 521 plates were wrong and 16 of those were not marked. A wrong plate that looks
right is worse than one marked for checking: nobody looks at it again.

Measured on the lab board (RK3588S) on 2026-12-31, on the same 299 photos:

| Way of reading | Right | Time for the characters |
|---|---|---|
| The model in use (`cct-s-v2`) | 287 (96.0%) | 43 ms |
| A smaller model (`cct-xs-v2`) | 289 (96.7%) | 6 ms |
| Two older models | 284 and 287 | 82 and 5.5 ms |
| **Accepted only when the first two agree** | **285 of 287 accepted (99.3%)** | about 49 ms |

Twelve photos (4%) are then left for a person. A larger plate finder did not help (113 to 115
of 120 against 114). In most of the misread photos looked at, glare hides part of a character, so
a better model on the same single photo has little to work with; another moment may.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Accepted plates can be trusted (Priority: P1)

Whoever looks at vehicle records sees plates that were accepted and plates that need
checking. An accepted plate is right 99 times in 100.

**Why this priority**: It is what the owner asked for, and the measured gain is already there.

**Independent Test**: Read the held-out photos, count the accepted plates and how many of
them are right.

**Acceptance Scenarios**:

1. **Given** a photo that two independent readings read the same and with enough confidence,
   **When** it is processed, **Then** the plate is accepted and matched to the vehicle register.
2. **Given** a photo that the two readings read differently, **When** it is processed, **Then**
   the capture is marked "Needs checking", shows the more likely plate, and is not matched to
   a vehicle by itself.
3. **Given** one of the two readings cannot run, **When** a photo is processed, **Then** the plate is
   still read, and is marked "Needs checking" instead of accepted.
4. **Given** a capture marked "Needs checking", **When** a user opens it, **Then** the page says
   why (readings differ, low confidence, only one reading, differs from the registered plate).

---

### User Story 2 - Several photos of the same vehicle (Priority: P2)

For each recognition the camera takes a few photos in a short moment. Glare that hides a
character in one is often gone in the next, so fewer captures need a person.

**Why this priority**: It should cut the number of captures to check, but that is not measured:
the photo collection has one photo per vehicle.

**Independent Test**: Play a sequence of one vehicle with glare in some photos and compare the
result with reading only the first photo.

**Acceptance Scenarios**:

1. **Given** a camera that answers quickly, **When** a recognition happens, **Then** several photos
   are taken within the photo time limit and combined into one capture with one plate.
2. **Given** the photos give different plates, **When** they are combined, **Then** the plate is
   accepted only if enough photos agree, otherwise the capture needs checking.
3. **Given** the next vehicle has moved in before the last photo, **When** the photos are
   combined, **Then** its plate is never accepted for the first person.
4. **Given** a camera that is slow or fails after the first photo, **When** the time is up,
   **Then** the photos taken so far are used.
5. **Given** a finished capture, **When** a user opens it, **Then** the photo shown is the one that
   best shows the accepted plate.

---

### User Story 3 - Help from the registered plate (Priority: P2)

The FaceID terminal already says who it is. If the reading is one character away from that
person's registered plate, the system suggests the registered plate, and a person confirms
it with one press.

**Why this priority**: It makes checking fast. It does not make a plate accepted, so it cannot
hide someone driving another person's vehicle.

**Independent Test**: Give a reading that differs in one character from the person's plate,
and one that belongs to somebody else; compare what is shown.

**Acceptance Scenarios**:

1. **Given** a reading one character away from a plate registered to the recognised person,
   **When** the capture is shown, **Then** it suggests that plate and stays "Needs checking".
2. **Given** the same reading is exactly a plate registered to someone else, **When** the
   capture is shown, **Then** it is marked as another person's vehicle as today, with no
   suggestion.
3. **Given** a suggestion, **When** an authorised user confirms it, **Then** the plate is corrected and
   matched, and the history keeps who did it and the original reading.

---

### User Story 4 - Work through what needs checking (Priority: P2)

An authorised user opens the captures that need checking, sees the photo and the possible
plates, and settles each with a press or a correction.

**Why this priority**: Without it the 4% would pile up; the existing correction already works.

**Independent Test**: Settle ten captures from the list and see them leave it.

**Acceptance Scenarios**:

1. **Given** captures that need checking, **When** the user filters by "Needs checking", **Then** only
   those are listed, newest first, with their number.
2. **Given** one of them, **When** the user confirms or corrects the plate, **Then** it leaves the
   list, is matched to the register, and the change is in the history.
3. **Given** a user without the right to correct plates, **When** they open the list, **Then** they can
   see but not settle.

---

### User Story 5 - Know the real accuracy at the gate (Priority: P3)

The owner sees how many plates were accepted, how many needed checking and how many
accepted plates a person found wrong, for a chosen period.

**Why this priority**: 99% can only be proved at the owner's own gate, but the feature is useful
before that.

**Independent Test**: With known corrections in a period, compare the figures with a count by
hand.

**Acceptance Scenarios**:

1. **Given** a period, **When** an authorised user opens the figures, **Then** they show captures with a
   plate, accepted, needing checking, and accepted ones corrected later.
2. **Given** the acceptance check, **When** a random sample of accepted plates is marked right
   or wrong by a person, **Then** the accuracy and the number checked are shown together.

### Edge Cases

- Both readings are wrong in the same way (2 of 299 photos): accepted and wrong. Only several
  photos, the registered plate or a person can find it.
- No plate in some or all photos; a plate half out of the photo; two plates in one photo.
- One-line car plates and two-line motorbike plates, and plates with older formats.
- The person has several registered plates, or two of them one character apart.
- The same person passes twice within a minute.
- The busiest minutes: several photos per vehicle must not make other captures late.
- A camera that cannot give more than one photo in the time limit.
- Captures made before this feature, and a reread of an old capture with one photo.
- Settings saved with a second model that is missing.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST read each plate in two independent ways and accept it only when
  both give the same plate and enough confidence.
- **FR-002**: Every capture with a plate MUST be either accepted, needing checking (with the
  reasons), or settled by a person.
- **FR-003**: A capture that needs checking MUST NOT be matched to a registered vehicle, counted
  as another person's vehicle or used for the direction as if it were accepted. Direction MAY use
  the recognised person's suggested plate and then says "Needs checking".
- **FR-004**: If only one way of reading works, the system MUST keep reading and mark the
  captures as needing checking; the settings page MUST say so.
- **FR-005**: The system MUST be able to take several photos per camera and recognition, 3 at
  first, from 1 to 5, set per installation. All of them MUST start within the present time limit
  for a photo (3 seconds after the event).
- **FR-006**: The first photo MUST be taken as early as today; the others MUST NOT delay the
  first photo of any other recognition.
- **FR-007**: Photos of one recognition MUST be combined so that two different vehicles are
  never merged into one plate: if clearly different plates appear, the earliest one is the
  candidate and the capture needs checking.
- **FR-008**: Only the photo that best shows the plate, and its plate crop, MUST be kept for good;
  the other photos of accepted captures are deleted after reading, those of captures needing
  checking when they are settled, and all under the present retention.
- **FR-009**: When a capture that needs checking is exactly one character away from exactly one
  plate registered to the recognised person, the system MUST suggest that plate. It MUST NOT
  accept it by itself.
- **FR-010**: Users with the present right to correct plates MUST be able to confirm the shown
  plate, take the suggestion, or type another; each is recorded with the user, time and the
  original readings.
- **FR-011**: The captures list MUST offer a "Needs checking" filter with the number of captures.
- **FR-012**: The system MUST show, for a period, the numbers in User Story 5, only to users who
  may see captures and only for their company.
- **FR-013**: Changing models or limits on the settings page MUST keep working, now for both
  readings, and MUST refuse two identical readings.
- **FR-014**: FaceID acknowledgements and attendance MUST NOT wait for or depend on any of this.
- **FR-015**: Existing captures MUST keep their plate, match and corrections; those marked as low
  confidence become "Needs checking".
- **FR-016**: The guide MUST tell the installer how to place the camera: no lamp shining onto the
  plate, a short exposure, the plate large and straight enough, checked with test photos by day
  and night.

### Key Entities

- **Plate capture** (existing): gains its status (accepted, needs checking, settled), the reasons
  and a suggested plate.
- **Plate reading** (existing): one per way of reading and photo, so that a decision can be
  explained later.
- **Capture photo**: one of the photos taken for a capture, kept only as FR-008 says.
- **OCR settings** (existing): gains the second reading model and the number of photos.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: At least 99% of the plates accepted by the system are right, on at least 1,000
  accepted plates from the owner's own gate, by day and night, checked by a person. This is
  the go-live test.
- **SC-002**: Until those photos exist: at least 99% of the accepted plates are right on the 299
  held-out photos, with at least 95% accepted.
- **SC-003**: At the owner's gate at most 5% of the captures with a plate need checking.
- **SC-004**: On the lab board at 40 recognitions a minute with two cameras, 95% of plates are
  ready within 1.5 seconds of the event, and photos are as early as before (0.5 seconds).
- **SC-005**: In the simulated rush hour no accepted plate belongs to the next vehicle.
- **SC-006**: A user settles a capture that has a suggestion in at most 5 seconds.
- **SC-007**: FaceID acknowledgement and attendance are unchanged: every event acknowledged,
  attendance right for everyone in the rush hour.

## Out of Scope

- Reading a live video without a FaceID event.
- Using the NPU (`007-npu-plate-ocr`). On the present figures the processor is fast enough; if
  SC-004 fails, that feature is the next step.
- Training a new model. Tried on the present collection, it gained under 1 point. It may
  follow once photos from the gate exist.
- Opening a barrier or refusing entry because of a plate.

## Assumptions

- The gate has one FaceID terminal and two cameras, and mostly motorbikes, like the 299 photos.
- The production computer at the gate is an RK3588 board like the lab board (8 cores, 8 GB, 128 GB
  SSD; owner, 2026-12-31). Speed is judged on that board, not on a PC, with plate reading kept
  on its four fast cores.
- Speed, load and end-to-end tests run on the lab board .253 (owner, 2026-12-31). The automated
  test suite also runs on the development PC.
- 299 photos are few: 285 of 287 is consistent with a true rate between about 97.5% and 99.9%.
  That is why SC-001 needs the owner's gate.
- Tests with several photos use made-up sequences until real ones exist; they show that the
  rules work, not how much they help.
- Photos of the owner's gate are personal data. They stay on the owner's computers and are
  never put in the repository.
- Approving this spec replaces two go-live conditions of `006-plate-cameras`: a specially trained
  model (FR-022) and 90% right plates (SC-004). SC-001 above takes their place.
