# Contract: Screens and actions

All screens are inside the existing Biometric module and follow its HTMX/CBV patterns
and permissions. Every state-changing action is a POST and is recorded in audit
history (FR-024).

| Screen | What changes | Permission |
|---|---|---|
| Device list / add form | New type "EBKN FaceID". The form asks for serial no. (validated), name, company and direction; EBKN hides IP/port/password. EBKN cards show the status badge (online / offline / pending / blocked, always with a text label), last seen, clock drift (flagged at > 5 min) and queued changes. | existing `biometric.view/add/change_biometricdevices` |
| Terminal actions | Approve · Block · Unblock · Sync time · Fetch logs (date range) · Import users · Copy connection URL | `biometric.change_biometricdevices` |
| Unknown terminals panel | Serials that tried to connect, each with **Add** prefilled | `biometric.add_biometricdevices` |
| Terminal employees | Existing "employees in device" list, extended with per-row sync state, face state and reason. Bulk assign by company or department. "Re-send" re-queues one row. | existing |
| Import users result | Terminal users with suggested employee matches (by numeric user ID, then badge ID), confirmed row by row (FR-018) | `biometric.change_biometricdevices` |
| Unmatched logs | Logs with no employee; map to an employee to apply (FR-010) | `biometric.change_biometricdevices` |
| Employee profile → "Attendance face photo" | Upload, replace or remove; preview; the last per-terminal face result | `biometric.manage_face_enrolment` (Q2) |
| Attendance entry / activity | Snapshot thumbnail, which opens full size through `/media/…` (media_access) | whoever can view that employee's attendance |
