"""Rename the operational DocType without renaming any document references."""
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
