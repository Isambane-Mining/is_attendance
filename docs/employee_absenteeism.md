> Historical implementation log. The current DocType is **Employee Absence**.
> See [current workflow](employee_absence_workflow.md) and
> [architecture review](employee_absence_architecture.md). Old names below describe
> earlier implementations, not current routes or permission configuration.

# Employee absenteeism — LAB implementation

> Current workflow (11 December 2026): the operational DocType is now **Employee
> Absence**, submittable, with manual operator totals and a standard WhatsApp print
> format. See [current workflow, migration and verification](employee_absence_workflow.md).
> The implementation history below retains earlier milestones.

Scope: is_attendance on existing juan branch, LAB juan.isambane.co.za only. No commits,
core edits, Employee creation, Attendance/Leave/payroll writes, or external messaging.

Design: Employee Absenteeism parent links Branch (label Site), Date, Day/Night,
supervisor/controller Employee; Employee Absence Detail links Employee and holds
absence type and optional remarks. Server validates and derives names/counts, rejects
duplicate employees and uses a unique hashed site/date/shift key for race protection.
Draft documents remain editable with Frappe optimistic concurrency and audit history.

The console is now report-only (2026-12-11). Capture and editing use the standard
Employee Absenteeism DocType form. Range reporting returns permission-filtered documents;
each shift has its own mockup-inspired canvas, PNG download and print. Direct canvas
rendering avoids a new HTML rasterizer dependency and ensures exports match previews.

Reuse System Manager, HR Manager/User, IR User, Production/Engineering supervisors,
Drill Supervisor, Production/Engineering Area Manager for capture; Production Manager,
Engineering Manager and Payroll Manager/User may read/report. Branch responsibility
settings and Branch User Permissions scope capture, search, list and report APIs.
Employee selectors expose only IDs/names/branches to authorised capturers, avoiding
changes to core Employee permissions. No new roles.

Execution/verification plan:
1. Write LAB integration acceptance tests; confirm absent schema fails before code.
2. Add schema/model, scoped permissions and APIs; migrate only the new DocTypes/Page
   to avoid applying unrelated pending app changes. Test creation, edits, duplicate
   rows/submissions, required values, counts, filters, empty results and access denial.
3. Implement capture/report UI, native canvas image rendering and navigation links.
4. Run Python/JS checks, relevant existing attendance regressions and authenticated
   LAB browser tests including multiple employees, editing, PNG pixels/dimensions,
   long remarks, mobile layout and print. Roll back synthetic DB fixtures.
5. Inspect final diff, record verification/results; no commit or push.

## Delivered interface and access

Open Attendance → Employee Absenteeism, or:
`https://juan.isambane.co.za/desk/attendance/employee-absenteeism-console`.
The direct `/desk/employee-absenteeism-console` route also works. The standard
DocType list remains at `/desk/employee-absenteeism`.

The console opens directly into a full-width Report interface with no tabs or capture
controls. Capture and editing remain available through the standard Employee Absenteeism
DocType list/form, which retains scoped Employee/Branch queries and immediate name
lookups. Reports provide inclusive site/date/shift filters, per-submission previews,
per-image PNG downloads, an Open Submission action to the standard form, and printing
of all image pages for a submission. Image pages use the mockup's ISAMBANE wordmark,
blue/light-blue/green bands, staff identities, totals and absence table. Generated
images contain only the report and are 1,800 pixels wide, at most 2,400 pixels tall.
Long rows continue on another page. Report whitespace is normalised for compactness.

### Data fields

Employee Absenteeism (editable, non-submittable; change history enabled):

| Field | Type | Notes |
| --- | --- | --- |
| site | Link → Branch | Required; label Site |
| date | Date | Required |
| shift | Select | Required; Day / Night |
| supervisor | Link → Employee | Required |
| supervisor_name | Data | Read-only; server-derived |
| controller | Link → Employee | Required |
| controller_name | Data | Read-only; server-derived |
| absent_employees | Table → Employee Absence Detail | Required; one or more rows |
| total_absent | Int | Read-only; server-derived |
| submission_key | Data | Hidden, unique SHA-256 of site/date/shift; race protection |

Employee Absence Detail (child):

| Field | Type | Notes |
| --- | --- | --- |
| employee | Link → Employee | Required; no duplicates within parent |
| employee_name | Data | Read-only; server-derived |
| absence_type | Select | Required; the five requested absence types |
| remarks | Small Text | Optional; maximum 1,000 characters |

The parent also has layout-only Section/Column Breaks. Frappe's normal owner,
creation, modified, modified_by and child-parent fields provide audit metadata.
No Employee, Attendance, Leave Application, Employee Checkin or payroll schemas change.

### Permissions

Capture/edit: System Manager, HR Manager, HR User, IR User, Production Supervisor,
Engineering Supervisor, Drill Supervisor, Production Area Manager, Engineering Area
Manager. Read/report only: Production Manager, Engineering Manager, Payroll Manager,
Payroll User. System Manager alone has delete permission. No new roles.

Both APIs and standard documents enforce the existing IS Attendance Settings
`hr_per_branch` responsibility mapping, intersected with applicable Branch User
Permissions. No branch assignments means unrestricted, matching the app's existing
convention. Scoped capturers can search only Employee identity fields in permitted
branches; ordinary users and guests cannot use these endpoints. Management readers
cannot use the capture-only Employee search. Loading an existing document always
checks its read and branch permissions before returning its stored identity fields.
Frappe's original modified timestamp is required on updates and stale edits fail.

## Loading failure: cause and corrections

1. The route `employee-absenteeism` collided with the identically named DocType;
   Frappe routed it to List view. The Page is registered with the distinct name
   `employee-absenteeism-console`, and navigation points to that Page.
2. The reproduced blank-page failure was JavaScript parsing: a Promise.all call in
   `open()` lacked its final closing parenthesis. The browser logged
   `SyntaxError: missing ) after argument list` from Frappe's page-script evaluator.
   Page registration never ran. Corrected the expression and added syntax checks.
   This was not a missing Python module or an asset HTTP failure.
3. A separate management-only failure happened when opening saved submissions:
   Link.set_value validated Employee identities using a create-gated query, which
   correctly returned PermissionError for readers. Saved controls now hydrate only
   the identities returned by the document/branch-checked load API. The query remains
   create-gated; role, branch and stale-edit protections were not relaxed.
4. This Frappe checkout uses modern module `Sidebar` records. The existing Attendance
   Sidebar export now contains the new Page link; the legacy Workspace Sidebar archive
   was left unchanged. Both sidebar routing and direct routing were browser-tested.

Review also identified and fixed save-response/edit races and image height overflow.
Their regression tests first failed, then passed after the fixes. The initial asset
build selected Node 20; rerunning with the installed Node 24.18.0 succeeded. No new
runtime dependency was installed.

## Verification results — LAB, 8 December 2026

- 11 server integration tests passed: schema, multiple employees, required fields,
  valid types, duplicate rows/submissions, actual database uniqueness, edits/counts,
  stale timestamps, filters/empty ranges, role denial, branch responsibility and
  Branch User Permission intersections. Employee, Attendance, Leave Application,
  Salary Slip and Employee Checkin counts are unchanged by operational capture.
- 13 existing Clocking Adjustment regression tests passed. The LAB runner supplies
  the mandatory employee_number missing from the old test fixture, bypasses Frappe's
  class-level master-data bootstrap, and rolls back every case. No core/test suite
  source was changed.
- Authenticated supervisor and management Chromium checks passed: Page/renderer
  loading, actual sidebar navigation, correct edit/read-only controls, opening a
  saved document, scoped selectors and reports, expected forbidden-site HTTP 403,
  zero browser console errors/failed requests/HTTP 5xx during normal use.
- Full browser acceptance passed: real Link autocomplete, two-employee capture,
  duplicate warning, delayed-response save lock, save/edit/reopen, duplicate-submission
  prompt, report preview, PNG signature/dimensions/header pixels, report-only print
  window and print invocation, long remarks/pagination, empty report and mobile width.
- Renderer checks passed for ordinary, 1,000-character and newline-heavy remarks;
  all image pages render nonempty PNG blobs within 1,800 × 2,400 pixels.
- Python compilation, JavaScript syntax checks, ESLint and git diff --check passed.
  ESLint emitted its existing legacy-config deprecation warning only.
- Targeted LAB DocType/Page/Workspace/Sidebar reloads succeeded. Asset build with
  Node 24 and LAB cache clearing succeeded. Full bench migration was intentionally
  avoided to preserve unrelated pending app changes.
- Server log inspection identified the expected permission-denial test entries;
  no unexpected module Python traceback remained in the verified flows.
- Synthetic submissions, temporary browser users/branch rows/sessions were removed;
  final Employee count is the original 1,433. All integration fixtures rolled back.

### Repeat the checks

From `/home/juan/juan-bench`:

```bash
env/bin/python apps/is_attendance/tests/verify_absenteeism_lab.py
env/bin/python apps/is_attendance/tests/verify_attendance_regressions_lab.py
node apps/is_attendance/tests/test_absenteeism_renderer.cjs
env/bin/python apps/is_attendance/tests/prepare_absenteeism_browser_lab.py
ABSENTEEISM_AUTH=/tmp/absenteeism-lab-auth.json node apps/is_attendance/tests/verify_absenteeism_roles_browser.cjs
ABSENTEEISM_AUTH=/tmp/absenteeism-lab-auth.json node apps/is_attendance/tests/verify_absenteeism_browser.cjs
env/bin/python apps/is_attendance/tests/prepare_absenteeism_browser_lab.py --cleanup
```

Always run cleanup, including after a failed browser test. The fixture session file
has mode 0600. The browser helper uses the already-installed Playwright in raven.

### Limits and remaining issues

No known functional issue remains from these checks. One report request supports up
to 200 matching submissions; a larger result asks the user to narrow the filters.
Remarks are limited to 1,000 characters. Multi-page submissions download one PNG per
page; Print includes all pages. Verification used Chromium and checked print-window
contents/invocation; it did not exercise a physical printer or other browser engines.
No commit, push or Live command was performed.

## Changed and created files

Paths below are relative to `apps/is_attendance/`:
- `docs/employee_absenteeism.md`
- `is_attendance/controllers/absenteeism.py`
- `is_attendance/hooks.py`
- `is_attendance/isambane_attendance/doctype/employee_absence_detail/__init__.py`
- `is_attendance/isambane_attendance/doctype/employee_absence_detail/employee_absence_detail.json`
- `is_attendance/isambane_attendance/doctype/employee_absence_detail/employee_absence_detail.py`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/__init__.py`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.js`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.json`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.py`
- `is_attendance/isambane_attendance/page/employee_absenteeism_console/__init__.py`
- `is_attendance/isambane_attendance/page/employee_absenteeism_console/employee_absenteeism_console.js`
- `is_attendance/isambane_attendance/page/employee_absenteeism_console/employee_absenteeism_console.json`
- `is_attendance/isambane_attendance/sidebar/attendance/attendance.json`
- `is_attendance/isambane_attendance/workspace/is_attendance/is_attendance.json`
- `is_attendance/public/js/employee_absenteeism_report.js`
- `tests/prepare_absenteeism_browser_lab.py`
- `tests/test_absenteeism_renderer.cjs`
- `tests/verify_absenteeism_browser.cjs`
- `tests/verify_absenteeism_lab.py`
- `tests/verify_absenteeism_roles_browser.cjs`
- `tests/verify_attendance_regressions_lab.py`

## Employee identity and naming follow-up plan

The requested follow-up keeps all current permissions, branch limits, timestamp
checks, report design and existing document IDs. Root cause: server validation fills
name fields only on save; the custom capture UI has no name controls or selection
handlers, standard-form handlers do not fetch identities, and Employee links show IDs.

Implementation sequence:
1. Add failing LAB identity, naming, saved-selector and browser checks.
2. Centralise limited Employee identity resolution (ID/name/branch/status) behind
   existing capture and branch/user-permission checks; use the same resolver for
   save validation. A shared client helper must discard stale async results.
3. Add explicit read-only personnel/row names and total to the custom page, and
   wire standard parent/child forms to the same helper. Preserve read-only hydration.
4. Use controller autoname plus Frappe's transaction-locked naming series, scoped
   to the actual document date and shift and shared across sites. Never rename on
   edit. Add permission-filtered saved-reference/site/date/shift search.
5. Verify actual LAB UI, async selection races, missing/inactive employees, standard
   forms, legacy/new report exports, simultaneous naming, permissions and regressions.
   Apply targeted schema reloads/build/cache clearing only on LAB; no commits/pushes.

### Follow-up implementation completed

The custom Capture page now displays read-only Employee Name alongside Employee
Number, separate Supervisor/Controller IDs and full names, Submission Details and
Personnel headings, and an immediately updated Total Absent. Long names wrap without
truncation. Both custom capture and the standard parent/child form use the same
`employee_absenteeism_identity.js` binding and `get_employee_identity` API. The same
server resolver supplies authoritative names on save; supplied client names are
ignored. Existing name fields are reused, with no duplicate schema or Employee rows.

Every lookup clears the prior name and carries a generation/current-ID check.
Removed rows, reopening documents and New invalidate older callbacks. Missing records
clear the name and show a hint; inactive/left/suspended records retain their real
names with a status hint, supporting historical capture. Role/branch/Employee User
Permission restrictions apply identically to exact lookup, search and save.

Native `fetch_from` is deliberately not used for these fields: operational supervisors
do not have general Employee read permission, and the generic fetch would require
broadening that HR access. The shared limited, capture-gated lookup provides the same
immediate behaviour while preserving the existing security boundary. Management
readers continue to hydrate names only from read/branch-checked saved documents.

New references are assigned by the Python controller, for example
`ABS-2026-12-08-DAY-00001` or `ABS-2026-12-08-NIGHT-00001`. The date is the selected
submission date, not the server's creation date. Each date/shift has a sequence shared
by all sites, so two sites on the same date and shift receive different consecutive
numbers. A transactional no-op upsert locks/initialises the Series row, then Frappe's
normal `make_autoname` allocator increments it. The upsert fixes the reproduced
first-use deadlock when simultaneous requests find no Series row to lock. There is
no intermediate commit. Reference allocation is server-side and transaction-safe.
Editing a document never renames it, even when its date/shift changes. Existing
`ABS-2026-00001` and other saved references remain valid; no rename/backfill was run.

Saved-submission autocomplete now searches/displays reference, site, date and shift
through normal permission-filtered `get_list`. The loaded-document status also shows
that context. Standard Link metadata includes the same search fields. The report
renderer/design is unchanged: it receives stored names and the correct legacy/new
reference. Regression checks inspect the total and page-number footer on every
rendered image page.

Review additionally reproduced an older saved-document load race: an Open response
could replace a newer Open or New state. A separate document-load generation and
capture edit lock now prevent this, without changing server permission checks.

### Follow-up verification

- 17 LAB integration tests passed, including immediate lookup, missing/inactive
  records, exact lookup scope, Employee/Branch User Permissions, untrusted client
  names, date/shift naming, cross-site numbering, saved metadata, stale edits,
  duplicate prevention and the previous regressions.
- A real concurrent first-series test passed: three sites submitting simultaneously
  received references ending 00001, 00002 and 00003. It failed with deadlocks before
  the locking upsert fix. Its records/counter are removed in finally.
- The new names browser suite passed with an existing 48-character Employee name:
  immediate parent/child names, rapid selection with delayed response, missing and
  inactive records, totals, save/reopen, Day/Night references, legacy metadata search,
  legacy/new PNG downloads and standard DocType parent/child events. It also proves
  that delayed Open responses cannot overwrite newer Open/New state.
- Existing custom-page acceptance and both actual supervisor/management role suites
  passed, including actual autocomplete, saved-document opening, read-only controls,
  branch denials, editing, empty reports, mobile width, PNG pixels and print. Final
  browser runs recorded zero console errors, failed requests or HTTP 5xx responses.
- The 13 existing Clocking Adjustment regressions passed with all fixtures rolled back.
- Image renderer cases passed for normal, long and newline-heavy remarks, bounded
  PNG dimensions, correct overall totals and `Page i/N` on every image.
- Python compilation, JavaScript syntax, ESLint and diff whitespace checks passed.
  Node 24 asset build and LAB cache clearing succeeded. New API availability required
  a graceful reload of the verified LAB Gunicorn master on port 8007; Live was not
  involved. An initial stale-worker HTTP 417 and one transient Socket.IO error were
  investigated; the final full browser runs passed without either error.

Additional repeatable commands:

```bash
env/bin/python apps/is_attendance/tests/verify_absenteeism_naming_concurrency_lab.py
ABSENTEEISM_AUTH=/tmp/absenteeism-lab-auth.json node apps/is_attendance/tests/verify_absenteeism_names_browser.cjs
```

Files changed/created in this follow-up (relative to `apps/is_attendance/`; earlier
module changes elsewhere remain preserved):

- `docs/employee_absenteeism.md`
- `is_attendance/controllers/absenteeism.py`
- `is_attendance/isambane_attendance/doctype/employee_absence_detail/employee_absence_detail.json`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.json`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.py`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.js`
- `is_attendance/isambane_attendance/page/employee_absenteeism_console/employee_absenteeism_console.js`
- `is_attendance/public/js/employee_absenteeism_identity.js` (new)
- `tests/verify_absenteeism_lab.py`
- `tests/verify_absenteeism_roles_browser.cjs`
- `tests/test_absenteeism_renderer.cjs`
- `tests/verify_absenteeism_names_browser.cjs` (new)
- `tests/verify_absenteeism_naming_concurrency_lab.py` (new)

No known functional issue remains from these checks. Existing report limits and the
Chromium/physical-printer verification scope above still apply. No Live change,
commit or push was performed.


## Report-only console — 2026-12-11

The custom console now contains only Site, From Date, To Date and Shift filters,
Generate Report, previews and per-image Download PNG/Print/Open Submission actions.
Tab navigation, capture controls, saved selector, custom row/name bindings, edit/save
state and all custom capture handlers/styles were removed after checking references.
The console no longer imports the identity helper; the standard DocType still does.
Open Submission uses `frappe.set_route("Form", "Employee Absenteeism", report.name)`.

The standard form's former Capture / Report button is now Report. Existing document
links to the console are still supported: the unchanged permission-checked
`load_submission` API provides site/date/shift to prefill filters and generate the
corresponding report. The console's capabilities check is retained. No Python API,
DocType schema, permission definition, naming rule, branch restriction, stale-edit
protection or renderer was changed. No migration is required for this frontend change.

Browser tests were updated for the new interface rather than retaining tests against
removed capture controls. Standard-form name/save/edit tests remain separate.
Verification results:

- The report-only test first failed against the prior interface (11 obsolete elements),
  then passed with no tabs/capture elements and an immediately visible full-width report.
- Administrator browser acceptance passed: actual Site autocomplete, site/date/shift
  filtering across Day/Night and two sites, PNG pixels/dimensions/download, printing,
  empty results, mobile layout and Open Submission/Report round trip to the standard form.
- An actual 23-employee submission produced multiple image pages; every image downloaded
  individually and the print document contained all pages. Synthetic submissions were
  deleted in finally. Renderer edge cases verify overall totals and Page i/N footers.
- Standard-form browser tests passed for immediate employee/supervisor/controller names,
  long names, delayed-selection race protection, save/reopen/edit and new references.
- 17 server integration tests and 13 existing Clocking Adjustment regressions passed;
  permissions, branch scope, duplicate prevention and stale-edit checks remain in place.
- Supervisor and management browser sessions passed the same report/navigation/export
  checks, retained standard-form write/read-only access, and rejected an unassigned
  branch with HTTP 403. Final browser suites recorded zero console errors, failed
  requests or HTTP 5xx responses.
- JavaScript syntax, app-configured ESLint and diff whitespace checks passed. The system
  ESLint 6 was incompatible with the existing es2022 config; the installed Raven ESLint
  successfully validated both changed production files without changing config.
- Node 24 LAB asset build succeeded and LAB cache was cleared.

Files changed in this update (relative to apps/is_attendance):

- `is_attendance/isambane_attendance/page/employee_absenteeism_console/employee_absenteeism_console.js`
- `is_attendance/isambane_attendance/doctype/employee_absenteeism/employee_absenteeism.js`
- `tests/verify_absenteeism_browser.cjs`
- `tests/verify_absenteeism_roles_browser.cjs`
- `tests/verify_absenteeism_names_browser.cjs`
- `docs/employee_absenteeism.md`

The pre-existing untracked console .bak file is preserved. No Live changes, commits or
pushes were made. Temporary browser users, branch assignments and sessions are removed
with the fixture helper after final verification.
