import hashlib
import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import getdate, get_link_to_form

from is_attendance.controllers.absenteeism import ABSENCE_TYPES, check_site, resolve_employee_identity


class EmployeeAbsenteeism(Document):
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
        for field in ('site', 'date', 'shift', 'supervisor', 'controller'):
            if not self.get(field):
                frappe.throw(_('{0} is required.').format(self.meta.get_label(field)))
        check_site(self.site)
        self.date = getdate(self.date)
        if self.shift not in ('Day', 'Night'):
            frappe.throw(_('Shift must be Day or Night.'))
        if not self.absent_employees:
            frappe.throw(_('Add at least one absent employee.'))
        seen = set()
        for row in self.absent_employees:
            if not row.employee or row.absence_type not in ABSENCE_TYPES:
                frappe.throw(_('Row {0}: Employee and a valid Absence Type are required.').format(row.idx))
            if row.employee in seen:
                frappe.throw(_('Employee {0} is already in this submission.').format(row.employee))
            if len(row.remarks or '') > 1000:
                frappe.throw(_('Row {0}: Remarks cannot exceed 1,000 characters.').format(row.idx))
            seen.add(row.employee)
            row.employee_name = resolve_employee_identity(row.employee)['employee_name']
        self.supervisor_name = resolve_employee_identity(self.supervisor)['employee_name']
        self.controller_name = resolve_employee_identity(self.controller)['employee_name']
        self.total_absent = len(self.absent_employees)
        self.submission_key = hashlib.sha256(json.dumps([self.site, str(self.date), self.shift]).encode()).hexdigest()
        existing = frappe.db.get_value(self.doctype, {'submission_key': self.submission_key, 'name': ['!=', self.name or '']}, 'name')
        if existing:
            frappe.throw(_('A submission already exists for this site, date and shift: {0}. Open it to edit.').format(
                get_link_to_form(self.doctype, existing)), frappe.DuplicateEntryError)
