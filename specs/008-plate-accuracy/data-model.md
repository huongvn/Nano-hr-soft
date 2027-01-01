# Data model: 008 Plate accuracy

Migration `platecam/0004_plate_review` (reversible).

## PlateOcrSettings (existing)

| Field | Rule |
|---|---|
| `second_model` | text, blank = default (`HORILLA_PLATE_OCR_SECOND_MODEL`, else `cct-xs-v2-global-model`); must differ from the first |
| `photos` | 1–5, default 3 |

## PlateCapture (existing)

| Field | Meaning |
|---|---|
| `review` | `""` no plate or not read yet, `accepted`, `check`, `settled` |
| `review_reasons` | list of `differ`, `low`, `single`, `photos`, `vehicles`, `registered` |
| `suggested_plate` | registered plate to offer, or blank |
| `auto_accepted` | the system accepted it; stays when a person changes the plate |
| `sample_result` | `""`, `right`, `wrong`, `unclear` (random accuracy sample) |
| `photo_number` | which photo `image` is, 1 at first |
| `photos_done` | no more photos will come |
| `reading_round` | 1, plus 1 for each "Read again" |
| `low_confidence` | removed: `True` becomes `review=check`, reason `low` |

Old rows: corrected → `settled`; low confidence → `check`; other rows with a plate → `accepted`.
`auto_accepted` = had a plate and was not low confidence. Matches do not change.

New state `more` ("Reading plate"): photos read so far do not settle it, more are coming.

```text
queued → pulling → ocr_queued → ocr_running → saved | no_plate
                        ↑             ↓
                        └──── more ←──┘   (new photo, or no more photos)
```

A person who corrects a capture while it is being read wins: the worker drops its result.

## PlatePhoto (new)

Photos of a capture other than `image`: `capture`, `number`, `image`, `taken_at`; unique
(`capture`, `number`). The file is deleted with the row. Rows are deleted when the capture is accepted,
settled or has no plate, and with the capture by retention.

When another photo shows the plate best, it changes places with `image`.

## PlateReading (existing)

One row per photo and way of reading: gains `photo_number` (blank for manual) and `round`. An
unreadable photo has a row with a blank plate, so a restart knows it was read.

## Who uses the status

| Use | Accepted | Settled | Needs checking |
|---|---|---|---|
| Matched to a vehicle, "another person's vehicle", "unknown plate" | yes | yes | no |
| Direction | yes | yes | only with a suggestion, shown with "Needs checking" |
