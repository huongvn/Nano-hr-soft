# Implementation Plan: Plates the System Accepts Are 99% Right

**Branch**: `008-plate-accuracy` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/008-plate-accuracy/spec.md`

## Summary

Every photo is read by two different models on the same plate crop. Up to 5 photos (3 at first)
are taken per camera and recognition. A plate is accepted only when the readings agree;
everything else is marked "Needs checking" with the reasons and, where possible, a suggestion
from the recognised person's registered plate. A person settles those from the captures list. A
figures page shows how many plates were accepted and how right they are on a random sample.

All of it stays inside the optional `platecam` app and its worker. The queue in `PlateCapture`
stays; extra photos are taken by their own threads so that first photos never wait for them.

## Technical Context

**Language/Version**: Python 3.12, Django 5.2

**Primary Dependencies**: those of 006 (fast-alpr 0.4.0, fast-plate-ocr 1.1.0, onnxruntime 1.23.2);
no new package. One more model file (`cct-xs-v2-global-model`, 3.2 MB, MIT, same source)

**Storage**: PostgreSQL (migration `platecam/0004`); photos in the media volume

**Testing**: Django test runner in the web container, stubbed cameras and OCR; accuracy, speed
and end-to-end runs on the lab board .253

**Target Platform**: Linux ARM64 board (RK3588, 8 cores, 8 GB); also x86-64

**Project Type**: Django web application with a separate worker process

**Performance Goals**: first photo as early as before (p95 0.5 s after the event); 95% of plates
ready within 1.5 s at 40 recognitions a minute with two cameras, worker on cores 4–7

**Constraints**: works offline; FaceID acknowledgement and attendance never wait for it; every photo
starts within `HORILLA_PLATE_MAX_DELAY` (3 s)

**Scale/Scope**: one gate, 1 terminal, 2 cameras, about 1,200 recognitions a day

## Constitution Check

| Principle | Touched | How it is met |
|---|---|---|
| I. Optional modules stay optional | yes | Only `platecam` changes; no other app imports the new code; tests with `HORILLA_DISABLED_APPS=platecam` |
| II. Tested change | yes | Tests in `platecam/tests`, no network, no real model, fixed dates; written before the code |
| III. Scoped and secure by default | yes | Company manager on all lists and figures; `biometric.manage_access_control` for every change, POST only; extra photos under the same media rule; `next` addresses checked |
| IV. Data and upgrade safety | yes | One reversible migration in the owning app; plates, matches and corrections kept; new model file listed under **Breaking** for offline installations |
| V. Conventions and quality gates | yes | ruff, Black, isort; Canopi theme classes, no raw colours |

No violations. Re-checked after the design: unchanged.

## Project Structure

### Documentation (this feature)

```text
specs/008-plate-accuracy/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/ui.md
├── quickstart.md        # checks, plus the camera placement guide (FR-016)
└── tasks.md
```

### Source Code (repository root)

```text
platecam/
├── decide.py            # NEW: pure rules: one photo, several photos, suggestion, accuracy range
├── review.py            # NEW: suggestion, settling, accuracy figures
├── ocr.py               # second reader on the same crop
├── worker.py            # extra photos, reading photo by photo, final decision
├── models.py            # PlatePhoto, review fields, settings fields
├── migrations/0004_plate_review.py
├── plates.py            # matching and direction use the review status
├── signals.py           # deletes files of extra photos
├── media_rules.py       # extra photos follow the capture's rule
├── forms.py views.py urls.py sidebar.py
├── templates/platecam/  # captures, capture, ocr_settings, accuracy, accuracy_sample, _review, _settle (NEW)
└── tests/               # test_decide, test_photos, test_review, test_accuracy (NEW) + existing
.env.dist, horilla/settings/base.py, CHANGELOG.md
```

**Structure Decision**: stay in the existing app. The rules live in `decide.py` without database or
model access, so they can be tested alone and run over the 299 photos unchanged.

## Complexity Tracking

None.
