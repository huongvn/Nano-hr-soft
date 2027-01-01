# UI contract: 008 Plate accuracy

VIEW = `attendance.view_attendance`, MANAGE = `biometric.manage_access_control`. All data is limited to
the user's company.

| Address | Method | Right | Does |
|---|---|---|---|
| `/platecam/captures/?match=check` | GET | VIEW or MANAGE | Only recognitions with a capture that needs checking, newest first; the filter shows the number of captures |
| `/platecam/captures/<id>/correct/` | POST `plate`, `next?` | MANAGE | Settles with this plate: the shown one, the suggestion or a typed one. Goes to `next` if it is on this site, else to the capture |
| `/platecam/captures/<id>/reread/` | POST | MANAGE | Reads all kept photos again |
| `/platecam/accuracy/?date_from&date_to` | GET | VIEW or MANAGE | Figures, last 30 days at first |
| `/platecam/accuracy/sample/?date_from&date_to` | GET | MANAGE | One random accepted plate not sampled yet |
| `/platecam/accuracy/sample/<id>/` | POST `result`, `plate?` | MANAGE | `right`, `wrong` (needs `plate`) or `unclear`; then the next one |
| `/platecam/cameras/ocr/` | GET, POST | MANAGE | Adds "Second reading model" and "Photos per recognition"; warns when the last plate was read in one way only |

**List row**: a plate that needs checking has an amber "Needs checking" with the reasons as text, and for
MANAGE "Confirm <plate>" and "Use <suggestion>".

**Capture page**: reasons, suggestion, the other kept photos, and readings with their photo number.

**Direction**: `in`, `out`, `check`, `unknown`, `reading`, plus `in_check` and `out_check` ("In · Needs checking").

**Reasons**: The two readings differ · Low confidence · Only one reading worked · The photos show different
plates · The photos may show two vehicles · One character away from the registered plate.
