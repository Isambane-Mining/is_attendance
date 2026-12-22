import hashlib
import json
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import getdate, get_link_to_form, now_datetime, cint
from is_attendance.controllers.absenteeism import (
    ABSENCE_TYPES, LEGACY_ABSENCE_TYPES, EQUIPMENT_CATEGORIES,
    check_site, resolve_employee_identity, validate_multi_skilled,
)

# Context-local server authority cannot be supplied through a client document/flags.
verification_write = ContextVar('employee_absence_verification_write', default=False)


class EmployeeAbsence(Document):
    def autoname(self):
        if not self.date or self.shift not in ('Day', 'Night'):
            frappe.throw(_('A valid Date and Shift are required before naming the submission.'))
        prefix = f"ABS-{getdate(self.date).isoformat()}-{self.shift.upper()}-"
        # A locking upsert also serialises the first use, when getseries has no row
        # to lock yet. It does not change an existing counter or commit the transaction.
        frappe.db.multisql({
            'mariadb': "INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, 0) "
                       "ON DUPLICATE KEY UPDATE `current` = `current`",
            'postgres': 'INSERT INTO "tabSeries" ("name", "current") VALUES (%s, 0) '
                        'ON CONFLICT ("name") DO UPDATE SET "current" = "tabSeries"."current"',
        }, (prefix,))
        self.name = make_autoname(prefix + ".#####")

    def validate(self):
        for field in ('site', 'date', 'shift'):
            if not self.get(field):
                frappe.throw(_('{0} is required.').format(self.meta.get_label(field)))
        check_site(self.site)
        self.date = getdate(self.date)
        if self.shift not in ('Day', 'Night'):
            frappe.throw(_('Shift must be Day or Night.'))
        # Reject borrowed child IDs through either the form or the legacy save API.
        for table in ('operator_availability', 'absent_employees', 'multi_skilled_allocations'):
            row_names = set()
            for row in self.get(table, []):
                if row.name and row.name in row_names:
                    frappe.throw(_('Duplicate child row reference.'))
                row_names.add(row.name)
                saved_parent = frappe.db.get_value(row.doctype, row.name, ['parent', 'parenttype', 'parentfield'], as_dict=True) if row.name else None
                if saved_parent and (saved_parent.parent != self.name or saved_parent.parenttype != self.doctype or saved_parent.parentfield != table):
                    frappe.throw(_('Child row belongs to another report.'), frappe.PermissionError)
        before = self.get_doc_before_save()
        self.legacy_absence_record = cint(before.legacy_absence_record) if before else 0
        self.submitted_on = before.submitted_on if before else None
        self.guard_verification(before)
        categories = set()
        for row in self.get('operator_availability', []):
            if row.asset_category not in EQUIPMENT_CATEGORIES:
                frappe.throw(_('Select a valid mining Asset Category.'))
            if row.asset_category in categories:
                frappe.throw(_('Duplicate Operator Availability category: {0}.').format(row.asset_category))
            categories.add(row.asset_category)
            try:
                count = Decimal(str(row.operator_count))
                if not count.is_finite() or count < 0 or count != count.to_integral_value():
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError):
                frappe.throw(_('Operator Count must be a whole number zero or greater.'))
        seen = set()
        old_rows = {r.name: r for r in before.absent_employees} if before else {}
        for row in self.absent_employees:
            old = old_rows.get(row.name)
            legacy = bool(self.legacy_absence_record and old and old.employee == row.employee
                          and old.absence_type == row.absence_type and row.absence_type in LEGACY_ABSENCE_TYPES)
            if not row.employee or (row.absence_type not in ABSENCE_TYPES and not legacy):
                frappe.throw(_('Row {0}: Employee and Illness, AWOP or Leave are required.').format(row.idx))
            if row.asset_category not in EQUIPMENT_CATEGORIES and not (legacy and not row.asset_category):
                frappe.throw(_('Row {0}: select an Asset Category.').format(row.idx))
            if row.employee in seen:
                frappe.throw(_('Employee {0} is already in this submission.').format(row.employee))
            if len(row.remarks or '') > 1000:
                frappe.throw(_('Row {0}: Remarks cannot exceed 1,000 characters.').format(row.idx))
            seen.add(row.employee)
            row.employee_name = resolve_employee_identity(row.employee)['employee_name']
        self.multi_skilled_available = validate_multi_skilled(
            self.get('multi_skilled_available'), self.get('multi_skilled_allocations') or [], seen,
        )
        for field in ('supervisor', 'controller'):
            self.set(field + '_name', resolve_employee_identity(self.get(field))['employee_name'] if self.get(field) else '')
        self.total_absent = len(self.absent_employees)
        self.submission_key = hashlib.sha256(json.dumps([self.site, str(self.date), self.shift]).encode()).hexdigest()
        existing = frappe.db.get_value(self.doctype, {'submission_key': self.submission_key, 'name': ['!=', self.name or '']}, 'name')
        if existing:
            frappe.throw(_('A report already exists for this branch, date and shift: {0}.').format(
                get_link_to_form(self.doctype, existing)), frappe.DuplicateEntryError)

    def before_submit(self):
        if {r.asset_category for r in self.operator_availability} != set(EQUIPMENT_CATEGORIES):
            frappe.throw(_('Capture Operator Availability for all nine equipment categories before submitting.'))
        if any(r.asset_category not in EQUIPMENT_CATEGORIES for r in self.absent_employees):
            frappe.throw(_('Every absent employee requires an Asset Category before submission.'))
        self.submitted_on = now_datetime()

    def guard_verification(self, before):
        old = {r.name: cint(r.leave_application_verified) for r in before.absent_employees} if before else {}
        if not verification_write.get() and any(cint(r.leave_application_verified) != old.get(r.name, 0) for r in self.absent_employees):
            frappe.throw(_('Leave Application Verified is controlled by the system.'), frappe.PermissionError)

    def before_update_after_submit(self):
        check_site(self.site)
        if not verification_write.get():
            frappe.throw(_('Submitted Employee Absence reports are read-only.'), frappe.PermissionError)
        # Frappe still validates every other field against Allow on Submit metadata.
        self.guard_verification(self.get_doc_before_save())
