# Employee Absence architecture review

Scope: `is_attendance`, LAB `juan.isambane.co.za`, branch `juan`. No core changes.

## Permission decision

Keep native role grants in `employee_absence.json`. Supervisors and Control Clerk
can create/edit drafts/submit; production, engineering and payroll readers have
read/print/report only. Existing grants are unchanged.

Retain exactly two narrowly scoped Frappe registrations, with implementation
co-located at `doctype/employee_absence/permissions.py`:

- `permission_query_conditions`: restrict standard lists, Link searches and reports.
- `has_permission`: restrict direct form/API reads and other document operations.

The installed Frappe `permissions.has_controller_permissions` reads `has_permission`
hooks; it does **not** discover a method on the `Document` subclass. Likewise,
`model.db_query.DatabaseQuery.get_permission_query_conditions` reads registered hooks
(and Server Scripts), not an owned DocType method. App ownership does not provide
an alternative local registration mechanism. Moving checks into `validate` alone
would expose out-of-branch reads and lists. Overriding core query/permission classes
or introducing Server Scripts would increase complexity.

The shared scope intersects `IS Attendance Settings.hr_per_branch` responsibility
assignments with applicable native Branch User Permissions. No responsibility rows
means no additional responsibility restriction; no applicable native restrictions
means no additional native restriction. Disjoint configured scopes mean **deny all**.
Administrator retains the established exemption. Employee User Permissions continue
to be enforced by Frappe and the scoped employee lookup/save validation. These
handlers only restrict access; role permissions continue to decide each operation.

Native User Permissions support a union of allowed Branch values, but do not read
this app's responsibility table. Generating User Permissions would require owning
and synchronising another permission store on settings/user/branch changes. Combining
existing native rows with generated rows would union rather than intersect them;
deleting all generated rows for a disjoint scope would restore the unrestricted
fallback. Doctype-specific native rules can be administered independently, but
replacing the responsibility policy requires an explicit policy/data migration.
That is outside this review. Keeping two registrations is the smallest compatible
alternative; their presence is required, rather than a bypass of native role grants.

API filters, employee identities and model validation reuse the same scope helpers.
No global wildcard hooks, new roles, permission data synchronisation, or changes to
other attendance/payroll security were introduced.

## Rename migration decision

Keep `patches.rename_employee_absence` registered under **pre_model_sync**. Older
installations can still own `Employee Absenteeism`; syncing only the new model
would leave historical data behind in the old table. Removing an already-run patch
from source also breaks upgrades from installations that have not run it.

Frappe's `rename_doc('DocType', ...)` moves the table and updates metadata, child
`parenttype`, Link options, DocPerm parents and DocType links such as Print Format
`doc_type`. Parent names, child IDs and their `parent` references, document dates,
statuses, modification timestamps and series counters are preserved. Subsequent
model sync installs the current schema, native grants and WhatsApp default format.
The old print format may remain linked to the renamed DocType; it is not deleted.

A real isolated LAB upgrade test found that `rename_doc` writes a Comment **after**
its `after_rename` handler commits the table rename. The following marker-column DDL
therefore failed with `ImplicitCommitError`. The patch now commits the completed
rename metadata/comment transaction before issuing more DDL. This is a migration
boundary only; ordinary document saves keep their existing transaction behaviour.

`legacy_absence_record` is necessary: old persisted reasons and missing equipment
categories must remain readable and editable unchanged, while new documents require
the current reasons. It is not inferred from dates or naming schemes. The model
sets new records to zero and preserves the stored marker on edits, rejecting client
attempts to manufacture historical exceptions. Existing rows are marked atomically
by adding the column with DEFAULT 1, then its default changes to zero. Existing
operator counts and historical child values are not populated or rewritten.

Cases:

- Neither DocType exists: no-op; fresh model sync creates the default-0 field.
- Old only: rename, commit completed rename, mark legacy rows, set future default 0.
- New only without marker: recover after a completed rename interrupted before DDL.
- Marker exists: preserve every existing value, restore future default 0; reruns do
  not mark new records historical.
- Both DocTypes exist: fail closed for manual investigation; never merge histories.

MariaDB DDL commits implicitly, so this is a resumable migration, not an atomic
transaction. Run normal migrations in maintenance mode. MariaDB is the deployed
LAB database; PostgreSQL support for this patch has not been claimed or tested.
A full fresh-site application install is distinct from the isolated fresh-schema
patch/model-sync scenario exercised here.

## Verification

`tests/verify_absence_architecture_lab.py` uses real LAB permission queries and
isolated custom DocTypes for real Frappe rename/MariaDB DDL. Only the old/new parent
names are redirected within the patch module. It never renames the operational
DocType. Exact synthetic metadata, records, print format and retained fixture tables
are removed. Run alone because DDL commits; do not run alongside rollback-based tests.

It covers supervisor/Control Clerk capture and submission, management read-only,
standard list and direct document denial, native-only and unrestricted fallback,
disjoint intersections, draft/submitted historical children, names/timestamps,
links, role permissions, print formats, fresh schema, reruns, interrupted migration
recovery and conflicting metadata. Existing absence/workflow and attendance suites
cover stale edits, submitted protection, lookup scope and no HR/payroll side effects.

Old-name references remain in this migration, migration tests, historical
documentation and the existing print-window title (a label, not a DocType lookup).
The console route/module retains its original
technical name for bookmarks; its standard Form route uses `Employee Absence`.
`docs/employee_absenteeism.md` is a historical implementation log, superseded by
`employee_absence_workflow.md` and this review; it is not the current schema contract.

Verified in LAB on 16 December 2026:

- Architecture integration/migration: 8/8 passed (real isolated rename/DDL).
- Absence API integration: 17/17 passed.
- Absence workflow/security integration: 14/14 passed.
- Existing Clocking Adjustment regressions: 13/13 passed, all fixture changes rolled back.
- Browser report/form access: supervisor, Control Clerk and management passed;
  no console, failed-network or 5xx errors. Filters, PNG, print and empty states passed.
- Renderer regression passed, including long content, all rows and bounded pagination.
- Python compilation and `git diff --check` passed.
- The installed LAB patch was also rerun successfully; hashes of all two operational
  parents and four absence child rows were unchanged. There remain zero captured
  availability rows on these historical documents. Reserved migration/browser
  records, metadata, tables, sessions and users were removed.

No JavaScript/schema changes required an asset build or full site migration. LAB
cache was cleared and the verified LAB Gunicorn process reloaded. No full fresh-site
install, PostgreSQL test or unrelated full-app bootstrap suite was run; the targeted
existing attendance runner deliberately avoids creating ERPNext bootstrap masters.
