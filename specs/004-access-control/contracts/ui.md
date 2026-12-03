# Contract: Screens and actions

All screens follow the Biometric module's HTMX patterns and Canopi theme classes
(`horilla_theme/BRAND.md`). Every state-changing action is a POST, scoped to the
user's companies and recorded in audit history (FR-018). GET never changes state.

| Screen | Content and actions | Permission |
|---|---|---|
| Sidebar → Attendance → **Access Control** | Shown when biometric is installed and the user holds either permission on the right | `manage_access_control` or `view_biometricdevices` |
| **Schedules** tab | List: name, company, a compact week strip (Mon–Sun, the windows per day), and the levels using the schedule. Create, edit and delete. | write: `manage_access_control` |
| Schedule editor | 7 day rows, each with 0–5 window rows (`HH:MM`–`HH:MM`). "Copy to Mon–Fri" and "Clear day". Errors are shown inline (end ≤ start, overlap, more than 5). An empty week asks for confirmation ("never"). It explains that a night window is entered as two windows. | `manage_access_control` |
| Delete schedule | Refused while a level uses it; the message lists those levels (FR-019) | `manage_access_control` |
| **Access levels** tab | List: name, schedule, terminals, assignment counts (employees, departments, companies) and terminal sync status. Create, edit and delete. | write: `manage_access_control` |
| Level editor | Name, company, schedule, terminals (EBKN devices the user may see), and assignments (employees, departments and companies, as multi-selects). On save, the limits are checked (FR-013). A refusal shows the list of violations; nothing is saved. | `manage_access_control` |
| **Validity dates** tab | Per company: the on/off state. **Switch on** opens a review: the enrolled employees outside their dates today (expired or not yet valid), each with its dates, source and an "Override" link; then a Confirm button. **Switch off** confirms in one step. | `manage_access_control` |
| Validity override (modal) | `Valid from` and `Valid to`, both optional, with Remove override. It shows the Work Information dates it replaces. | `manage_access_control` |
| **Check an employee** (search) → employee access view | Per enrolled terminal: unrestricted or limited; the levels with their source; a week grid of the combined windows; the validity dates and their source; an expired or not-yet-valid badge; and the sync state (in sync / waiting / failed + reason). Read-only. | `view_biometricdevices` + may view the employee |
| Terminal card (002) | New line: "Access: in sync" or "N waiting" or "failed (reason)" | existing |
| Employees on terminal (002) | Per row: an "Access" link to the employee access view | existing |

## Messages (examples, translatable)

- **Limit refused**: "Not saved. Nguyễn Văn A on Main gate would need 6 time windows
  on Monday (the terminal allows 5)." or "Main gate would need 51 time patterns (the
  terminal allows 48)."
- **Schedule in use**: "This schedule is used by: Main gate – office, Warehouse.
  Change those levels first."
- **Switch-on review**: "3 enrolled employees would be refused from today:" followed by
  the list.
