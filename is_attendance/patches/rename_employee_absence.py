"""Upgrade pre-Employee Absence installations BEFORE model sync.

Keep this registered patch for installations still owning Employee Absenteeism.
Frappe rename_doc renames the table and updates metadata, child parenttype,
Link options and DocType links (including permissions and print formats). Parent
names, child names/parent IDs and existing naming-series counters are unchanged.
Model sync then supplies the current fields, role grants and default print format.

The marker is a compatibility boundary: unchanged persisted legacy absence reasons
and missing old category data remain readable/editable without admitting those
values on new reports. It is not derived from the ABS name or date, since both old
and new references may coexist. Parent validation prevents client forgery.

MariaDB DDL commits implicitly. Adding DEFAULT 1 atomically marks the renamed
rows, then DEFAULT 0 protects future inserts. If interrupted after either DDL,
a rerun retains existing marker values. No row UPDATE or renaming is repeated.
Fresh installs with neither DocType return; model sync creates the default-0 field.
Both names present is ambiguous and fails closed rather than merging data.
Run with the normal migration/maintenance lifecycle, not during active capture.
See docs/employee_absence_architecture.md and verify_absence_architecture_lab.py.
"""
import frappe


def execute():
    old, new = 'Employee Absenteeism', 'Employee Absence'
    if frappe.db.exists('DocType', old):
        if frappe.db.exists('DocType', new):
            frappe.throw('Both absence DocTypes exist; refusing to merge historical data.')
        previous = frappe.flags.in_patch
        frappe.flags.in_patch = True
        try:
            frappe.rename_doc('DocType', old, new, force=True)
        finally:
            frappe.flags.in_patch = previous
        # after_rename commits the table DDL, but rename_doc subsequently writes
        # a Comment. Flush that completed metadata transaction before the next
        # DDL statement, otherwise Frappe raises ImplicitCommitError.
        frappe.db.commit()
    elif not frappe.db.exists('DocType', new):
        return  # Fresh installation: model sync creates the new schema.
    # Resume safely if interrupted after Frappe's DDL rename commit. Once this
    # column exists, subsequent executions never mark newly created documents.
    if not frappe.db.has_column(new, 'legacy_absence_record'):
        # The DDL default marks historical rows atomically, even if migration stops
        # immediately afterwards. ORM defaults and validation set new records to zero.
        frappe.db.sql('ALTER TABLE `tabEmployee Absence` ADD COLUMN `legacy_absence_record` INT NOT NULL DEFAULT 1')
    frappe.db.sql('ALTER TABLE `tabEmployee Absence` ALTER COLUMN `legacy_absence_record` SET DEFAULT 0')
    frappe.clear_cache(doctype=new)
