# Employee Absence implementation plan

Goal: evolve the existing operational document into Employee Absence with submitted,
immutable shift totals and a standard WhatsApp print format. LAB/juan only; no commits.

1. Snapshot historical documents; test the new schema/workflow before implementation.
2. Rename the existing DocType with an idempotent pre-model patch (Frappe rename),
   preserving names, child links, User Permissions and historical reasons. Keep site as
   the stable internal Branch field. Reload only affected schemas on LAB.
3. Reuse the nine existing mining Asset Category links, including FEL/Diesel Bowsers.
   Add Operator Availability, new absence categories and protected verification field.
   Require all nine category totals before submission; allow historical drafts without
   totals, zero absentees and optional personnel. Never derive a roster from Employees.
4. Reuse Control Clerk and existing capture roles with submit rights. Keep managers
   read-only and all branch/Employee scope. Protect verification in server hooks with a
   non-whitelisted, Administrator-only update helper for a future controller; no scheduler.
5. Ship a standard Print Format, update the report-only console/PNG for new content,
   retain historical output and old console routes. Add standard-form today lifecycle.
6. Verify schema migration/idempotency/history, server/security workflow, role browser
   capture/submit/read-only, print PDF pagination, PNG, and existing attendance regressions.
