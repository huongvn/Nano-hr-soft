# Tasks: Plates the System Accepts Are 99% Right

**Input**: plan.md, spec.md, research.md, data-model.md, contracts/ui.md, quickstart.md

**Tests**: required by constitution II; written before the code of each story.

## Phase 1: Foundation (blocks all stories)

- [x] T001 Models `PlatePhoto`, review, photo and settings fields in `platecam/models.py`; reversible migration `platecam/migrations/0004_plate_review.py` with the old rows (FR-015); migration test in `platecam/tests/test_review.py`
- [x] T002 Setting `HORILLA_PLATE_OCR_SECOND_MODEL` in `horilla/settings/base.py` and `.env.dist`

## Phase 2: User Story 1 - Accepted plates can be trusted (P1)

- [x] T003 [P] [US1] Tests of the one-photo rule (R1) in `platecam/tests/test_decide.py`
- [x] T004 [P] [US1] Tests of the second reader in `platecam/tests/test_ocr.py`: same crop, one reader missing, identical names
- [x] T005 [US1] `platecam/decide.py`: `judge_photo`, distance
- [x] T006 [US1] Second reader in `platecam/ocr.py` (FR-001, FR-004)
- [x] T007 [US1] `platecam/worker.py` stores both readings, status and reasons; `platecam/plates.py` matching, rematching and direction (FR-002, FR-003); tests in `test_worker.py`, `test_direction.py`
- [x] T008 [US1] Settings form and page: second model, refuse identical, one-way warning (FR-004, FR-013); tests in `test_ocr_settings.py`
- [x] T009 [US1] Status and reasons in `captures.html`, `capture.html`, `_review.html`; camera test message

**Checkpoint**: 299 photos on the board meet SC-002.

## Phase 3: User Story 2 - Several photos (P2)

- [x] T010 [P] [US2] Tests of combining photos (R5) in `platecam/tests/test_decide.py`
- [x] T011 [P] [US2] Tests of extra photos in `platecam/tests/test_photos.py`: time limit, giving way, failure after the first, identical photo, early stop, restart, best photo, deleted files, correction while reading
- [x] T012 [US2] `combine` in `platecam/decide.py`
- [x] T013 [US2] Extra-photo threads, state `more`, reading photo by photo, recovery in `platecam/worker.py` (FR-005 to FR-008)
- [x] T014 [US2] Files and rights of extra photos in `platecam/signals.py`, `platecam/media_rules.py`; "Photos per recognition" setting

## Phase 4: User Story 3 - Registered plate (P2)

- [x] T015 [P] [US3] Tests of the suggestion (R6) in `platecam/tests/test_review.py`
- [x] T016 [US3] Suggestion in `platecam/review.py` and the worker (FR-009)

## Phase 5: User Story 4 - Work through what needs checking (P2)

- [x] T017 [P] [US4] Tests in `platecam/tests/test_review.py`: filter and number, confirm, suggestion, typed, rights, company, foreign `next`
- [x] T018 [US4] Filter, buttons, kept photos and settling in `review.py`, `views.py`, `captures.html`, `capture.html` (FR-010, FR-011)

## Phase 6: User Story 5 - Real accuracy (P3)

- [x] T019 [P] [US5] Tests in `platecam/tests/test_accuracy.py`: figures against a hand count, sample, rights, company
- [x] T020 [US5] Accuracy page and sample in `views.py`, `urls.py`, `sidebar.py`, `accuracy.html`, `accuracy_sample.html` (FR-012)

## Phase 7: Finish

- [x] T021 `CHANGELOG.md` (Breaking: second model file offline), 006 documents point to 008
- [x] T022 ruff, Black, isort, migrations check; full suite; suite with `platecam` disabled (FR-014)
- [x] T023 Pages looked at in the browser, desktop and phone width
- [x] T024 Board .253: 299 photos, rush hour, speed; results in `specs/008-plate-accuracy/live-check.md` (SC-002, SC-004, SC-005, SC-007)
- [ ] T025 (owner) Go-live test at the gate (SC-001, SC-003)

## Dependencies

T001, T002 → US1 → US2; US3 needs US1; US4 needs US1 and US3; US5 needs US1 and US4.
