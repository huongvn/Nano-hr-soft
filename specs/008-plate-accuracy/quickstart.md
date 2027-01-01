# Quickstart: 008 Plate accuracy

## 1. Place the camera (FR-016)

Most misreads in the test photos come from glare that hides part of a character. No model repairs that.

1. No lamp or headlight may shine onto the plate from beside the camera. Put lamps at an angle of 30° or
   more, and switch off the camera's own white light. Infrared is only fine if the plate does not glare.
2. Exposure 1/500 s or shorter by day and 1/250 s or shorter at night; add light instead of time.
3. The plate at least 100 pixels wide in the photo, better 150, for two-line motorbike plates as well.
4. At most 30° from the side and 30° from above.
5. Aim at the place where the vehicle stands when FaceID answers, and keep the next vehicle out of the photo.
6. Save the snapshot on the camera as JPEG with at least 80% quality.
7. Check: 20 photos by day and 20 at night with **Test camera** or real passes. Characters must be readable
   by eye in all of them, and at most 1 in 20 should need checking. If not, move the camera or the lamp.

The numbers in 2 to 4 are starting points from common practice, not measured here; step 7 decides.

## 2. Models without internet

The worker loads two reading models. On a computer without internet, put `cct-xs-v2-global-model.onnx` and its
`.yaml` into the `platecam_models` volume next to the first and choose it as "Second reading model". Until then
every plate is marked "Needs checking" and the settings page says so.

## 3. Automated tests

```bash
docker exec -w /app -e HORILLA_DISABLED_APPS= nano-hr-soft-web-1 \
  python manage.py test platecam biometric --keepdb --noinput
```

## 4. Checks on the lab board (.253)

| Check | Expected |
|---|---|
| 299 held-out photos through `recognize_image` and `decide` | ≥ 99% of accepted right, ≥ 95% accepted (SC-002) |
| Rush hour, 40 a minute, two cameras, a new picture for each photo | first photo p95 ≤ 0.5 s, plate p95 ≤ 1.5 s (SC-004) |
| Same run, accepted plates of the next vehicle | 0 (SC-005) |
| Same run, acknowledgements and attendance | all, all right (SC-007) |

## 5. Go-live test at the gate (SC-001)

Open **Vehicles → Accuracy**, choose the period, press **Check a sample** and mark plates until at least 1,000
are checked, by day and night. Go live when at least 99% are right.
