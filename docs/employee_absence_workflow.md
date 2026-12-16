# Employee Absence — Control Room workflow

Implemented on LAB `juan.isambane.co.za`, branch `juan`, 11 December 2026.

## Control Room instructions

1. Open **Attendance → Employee Absence → New** (or `/desk/employee-absence`).
2. Select Branch, confirm today's Date, then choose Day or Night. Existing dates
   are never overwritten. Supervisor and Controller are optional Employee links;
   selecting them immediately displays their full names.
3. The nine Operator Availability categories appear automatically, in the required
   order, with counts of zero. Enter the actual count for each category directly in
   the table. Categories and row add/delete/reorder controls are locked.
   Counts are entered manually; neither employees nor totals are copied from a roster
   or previous shift. All nine categories are required before Submit.
4. Add each absent employee once, choose Asset Category and Illness, AWOP or Leave.
   Employee full names appear immediately. A shift with no absentees is valid.
5. Save the draft, review it, then Submit and confirm. Submitted reports are read-only.
   Resolve any branch/date/shift duplicate by opening the existing document.
6. Print using the default **Employee Absence WhatsApp** format, or use **Report**
   to open that shift in the report-only console for PNG download/printing.
   Attendance → **Employee Absence Reports** opens the date-range console directly.

Leave Application Verified is read-only and starts unchecked, including for Leave.
It remains unchecked until Eben's future controller finds approved leave for the
employee/date. This task adds no daily verifier or scheduler.

## Schema and permissions

The existing **Employee Absenteeism** DocType/table was renamed to **Employee Absence**;
this is one evolved operational document, not a second attendance database. It is now
submittable. Existing ABS document references and date/shift sequence rules remain.

Parent fields retained: `site` (Link Branch, now labelled Branch), `date`, `shift`,
`supervisor`/`supervisor_name`, `controller`/`controller_name`, `absent_employees`,
`total_absent`, and the unique `submission_key`. Added:

- `operator_availability`: Table → Employee Operator Availability.
- `submitted_on`: server-recorded, read-only submission timestamp.
- `legacy_absence_record`: hidden, read-only migration marker; client values cannot
  make a new report historical or remove the marker from an existing historical report.

**Employee Operator Availability** is a new child with `asset_category` (Link Asset
Category) and `operator_count` (Int). Counts must be non-negative whole numbers;
duplicate categories are rejected. Counts default to zero on new rows; no illustrative counts or employee defaults are set.

**Employee Absence Detail** has these core fields: `asset_category` (Link Asset Category),
`employee` (Employee Link), `absence_type` (Select: Illness/AWOP/Leave), and
`leave_application_verified` (Check, default 0, read-only, Allow on Submit). The existing
read-only `employee_name` remains for immediate identity display and saved reports.
Existing `remarks` are retained, hidden on new reports and visible on historical forms.

The existing mining Site Organogram already links these Asset Category master records:
ADT, Excavator, Dozer, Grader, Service Truck, Diesel Bowsers, Water Bowser, TLB and FEL.
They are reused rather than creating categories. Reports display Diesel Bowser and
Front End Loader for the latter master aliases. The category selector exposes only
these nine verified mining categories, not unrelated fixed-asset classes.

The existing **Control Clerk** role (already assigned in LAB) can create, edit drafts
and submit. Existing authorised supervisors, HR and System Manager retain capture
access and gain Submit. Existing production/engineering/payroll management readers
retain read/print/report access without create/write/submit. No roles were invented;
no existing users' roles were changed. Branch responsibility and Branch/Employee User
Permissions remain enforced in lists, forms, lookups, saves and reports.

Parent validation rejects forged verification bits. Both child controllers reject
independent child insert/save/update paths, including generic `frappe.client.save`,
which would otherwise bypass parent validation. Ordinary users cannot update submitted
reports. Frappe still validates all non-Allow-on-Submit fields and modified timestamps.

For Eben's trusted controller, the non-whitelisted Python helper
`is_attendance.controllers.absenteeism.set_leave_verification(name, row_name, verified,
expected_modified=None)` accepts only Administrator/system calls and changes one
existing submitted row's verification bit. It uses context-local server authority,
not client-supplied document flags. The caller must first establish approved leave for
the correct employee/date; the helper performs no matching or leave creation/approval.
The optional timestamp rejects a stale verification attempt. It never commits internally.

## Standard print and PNG reports

**Employee Absence WhatsApp** is a standard app-owned Jinja Print Format, shipped in
`isambane_attendance/print_format/employee_absence_whatsapp/employee_absence_whatsapp.json`
and set as the DocType's default. Normal app migration installs it in other environments.
It includes ISAMBANE branding, branch/date/shift/status, supervisor/controller, all
operator totals and their sum, employee names/categories/reasons/verification state,
overall absence count, document reference and submission timestamp. Table headers
repeat across pages and PDF footers show reference and Page N/total.

The report-only console keeps its existing route `/desk/employee-absenteeism-console`,
Site/date/shift filters, empty-state handling, PNG downloads and printing. Capture tabs
remain removed. New PNGs include operator totals, categories and verification state;
large reports split into numbered 1800px-wide images, bounded to 2400px height. Every
image retains overall totals and numbering. Open Submission opens the standard new
DocType form; the form's Report action prefills the console for that document.

## Migration and history

`is_attendance.patches.rename_employee_absence` is registered in **pre_model_sync**.
It uses Frappe's DocType rename, which preserves record names and updates DocType
links, child parent types and User Permission references. It refuses to merge if both
DocTypes already exist. On a fresh install model sync creates only Employee Absence.

Frappe's table rename commits DDL internally. The patch resumes safely if interrupted
after that rename. It adds the historical marker with SQL default 1 atomically for
existing rows, then changes the default to 0 for new records. Reruns do not re-mark
new operational reports. No historical document was submitted, renamed or converted.

Both LAB historical documents were compared to a pre-migration snapshot: references,
creation/modified timestamps, branches/dates/shifts, employee row IDs, absence reasons
and remarks were unchanged. Their original reasons remain valid only for unchanged
persisted historical rows; new rows cannot use the old reason vocabulary. Historical
forms and reports work without operator totals. Submitting an upgraded historical
draft requires completing its nine totals and employee categories explicitly.

LAB deployment used the registered rename patch and targeted reloads of the affected
DocTypes, Print Format, Page, Sidebar and Workspace. No full migration of unrelated
apps was run. Node 24 asset build and LAB cache clearing were performed. Only the
verified LAB Gunicorn master at port 8007 was gracefully reloaded.

Browser verification exposed an existing LAB realtime configuration problem: with
developer mode enabled and no webserver_host, Socket.IO called
`https://juan.isambane.co.za:8007` although that Gunicorn port serves plain HTTP.
LAB `sites/common_site_config.json` now sets `webserver_host` to `http://127.0.0.1`,
and only the LAB realtime process was restarted. Callback and realtime handshake
checks returned HTTP 200; final browser suites had zero console/network/5xx errors.
Authentication, permissions and core source code were not changed.

## Verification

- 14 new workflow/security integration tests: submit, all nine categories, zero counts,
  duplicates/negative/fractional counts, zero absentees, new/legacy reasons, original
  history/edit compatibility, Control Clerk/management scope, protected verification,
  post-submit system update, stale update, borrowed child IDs and direct child-save
  bypass prevention. The direct-save test reproduced the bypass before its fix.
- 17 existing absence integration regressions: names, permissions, Branch/Employee User
  Permissions, duplicate records/employees, stale edits, counts, naming and filters.
- Actual Control Clerk browser create/Save/Submit confirmation for Day and Night,
  manual nine-category totals, today default/existing date preservation, employee
  names, all three types, immutable submitted form and verification remaining false.
  Malicious direct child HTTP saves return 403 without changing the saved document.
- Administrator, supervisor, management and Control Clerk report-only console browser
  tests: scoped autocomplete, filters, PNG pixels/downloads, multi-page exports and
  print, standard-form Open/Report round trip, standard Print Format access, empty
  results and mobile layout. Actual branch denial remains 403.
- Standard-form names browser regression: immediate names, long names, delayed-response
  race, draft save/reopen/edit and historical form/report access.
- A real standard PDF of 60 employees rendered across three pages with every name,
  all nine categories, verification states and reference/page footer. Layout inspected.
- Renderer edge tests cover long/newline-heavy historical remarks and new 60-employee
  reports, repeating operator/absence totals, page numbers and bounded image dimensions.
- Actual three-connection first-series naming test passed across three sites.
- 13 existing attendance/Clocking Adjustment regressions passed with data rolled back.
- Python compilation, JavaScript syntax, app ESLint and whitespace checks passed.

Synthetic documents/users/sessions are removed after tests; server test data rolls back.
The source code adds no writes to Employee Checkin, Leave Application, Clocking Adjustment,
HRMS Attendance or payroll, and tests check the official HR record counts stay unchanged.

## Limits

The referenced Uitgevallen spreadsheet was not included with the text attachment.
The format follows the supplied section/category specification and existing ISAMBANE
colours; exact spreadsheet cell-by-cell matching has not been verified. PDF and browser
print output were tested, not a physical printer or WhatsApp delivery. Approved-leave
matching and scheduling are intentionally left for Eben's separate controller.

Old saved references are unchanged, but the standard DocType list/form route is now
`/desk/employee-absence`. Existing console document links remain supported. Other target
environments must have the same nine mining category records before capture.

No Live changes, commits or pushes. Existing uncommitted work and the untracked console
backup file remain preserved.


## Changed files

Paths are relative to `apps/is_attendance` unless otherwise noted. Earlier report-only
changes remain included in the working tree. No unrelated files were reset.

- Renamed `is_attendance/isambane_attendance/doctype/employee_absenteeism/` to
  `.../doctype/employee_absence/` (`__init__.py`, JSON, Python controller and form JS).
- `is_attendance/isambane_attendance/doctype/employee_absence_detail/employee_absence_detail.json`
- `is_attendance/isambane_attendance/doctype/employee_absence_detail/employee_absence_detail.py`
- New `is_attendance/isambane_attendance/doctype/employee_operator_availability/`
  (`__init__.py`, JSON and Python controller).
- New `is_attendance/isambane_attendance/print_format/employee_absence_whatsapp/`
  (`__init__.py` and standard JSON).
- `is_attendance/controllers/absenteeism.py`, `is_attendance/hooks.py`,
  `is_attendance/patches.txt`, new `is_attendance/patches/rename_employee_absence.py`.
- `is_attendance/isambane_attendance/page/employee_absenteeism_console/employee_absenteeism_console.js`
- `is_attendance/isambane_attendance/page/employee_absenteeism_console/employee_absenteeism_console.json`
- `is_attendance/isambane_attendance/sidebar/attendance/attendance.json`
- `is_attendance/isambane_attendance/workspace/is_attendance/is_attendance.json`
- `is_attendance/public/js/employee_absenteeism_identity.js`
- `is_attendance/public/js/employee_absenteeism_report.js`
- Tests: `prepare_absenteeism_browser_lab.py`, `test_absenteeism_renderer.cjs`,
  `verify_absenteeism_browser.cjs`, `verify_absenteeism_lab.py`,
  `verify_absenteeism_names_browser.cjs`, `verify_absenteeism_naming_concurrency_lab.py`,
  `verify_absenteeism_roles_browser.cjs`; new `verify_employee_absence_lab.py`,
  `verify_employee_absence_browser.cjs`, `verify_employee_absence_print_lab.py`.
- Documentation: this guide, `docs/employee_absenteeism.md`, and
  `docs/superpowers/plans/2026-12-11-employee-absence.md`.
- LAB-only runtime configuration: `/home/juan/juan-bench/sites/common_site_config.json`
  (`webserver_host` key as described above).


## Automatic Operator Availability — follow-up

New empty Employee Absence forms now seed all nine rows using the existing scoped
category lookup and its server-defined order. Exact master IDs are reused, including
Diesel Bowsers and FEL; no Asset Category records are created. Each Operator Count
starts at zero and can be edited inline. Asset Category is read-only; row addition,
deletion and reordering are disabled in this grid.

The onload handler runs only for a new document whose table is empty. It rechecks the
document identity, new/saved state and table contents after the asynchronous lookup,
so a late response or repeated onload cannot duplicate rows or replace captured counts.
Saved, submitted and historical documents are not seeded or saved automatically.
Existing print templates already iterate the captured rows and retain zero counts.

Follow-up changes: Employee Absence form JS, Employee Operator Availability JSON
(read-only category, count default 0, editable grid), Control Clerk browser regression,
standard-form browser readiness for the asynchronous defaults, and this guide.

Browser coverage now checks all nine automatic rows/order/zero defaults, actual count
input, locked category/add/delete controls, repeated new-form onload/refresh, draft
save/reopen/edit preserving child IDs/counts, Day/Night submit, and all nine printed
categories in order including zeros. Existing server, permissions, historical report,
PDF and attendance regressions are retained. LAB child schema reloaded, assets rebuilt
and cache cleared. No backend submission, permission or stale-edit check was changed.

Architecture rationale, retained permission hooks and upgrade safety are documented
in [Employee Absence architecture review](employee_absence_architecture.md).
