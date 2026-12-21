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

## Release and historical LAB data

The supported `version-16` base has no earlier Employee Absenteeism DocType.
Normal model sync creates Employee Absence on first deployment. This PR does
not register or run a rename, deletion, backfill, or data migration for this
feature.

Some development LAB records predate the final schema. Existing
`legacy_absence_record` values are respected when reading/editing those rows,
without changing their markers. New records default to zero; client-supplied
markers cannot disable validation. The existing console route remains valid.

## Verification

`tests/verify_absence_architecture_lab.py` exercises LAB permissions using
transactions that roll back. `tests/verify_employee_absence_lab.py` demonstrates
the capture, submit, reopen, report, and existing Employee/branch integration
without changing HR attendance, leave, or payroll records. The renderer tests
cover PNG content and pagination separately.
