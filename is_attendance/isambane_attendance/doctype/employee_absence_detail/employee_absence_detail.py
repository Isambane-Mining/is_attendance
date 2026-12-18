import frappe
from frappe.model.document import Document
from is_attendance.controllers.absenteeism import LEGACY_ABSENCE_TYPES


class EmployeeAbsenceDetail(Document):
    def validate(self):
        # Parent saves persist children directly after validating the entire report.
        # Generic frappe.client.save on a child must never bypass those checks.
        frappe.throw('Edit child rows through the parent Employee Absence document.', frappe.PermissionError)

    before_insert = validate
    before_update_after_submit = validate
    on_trash = validate

    def _validate_selects(self):
        # Keep original historical reasons byte-for-byte. Only this Select exists on
        # this child, and only a persisted, unchanged historical row gets the exception.
        if self.absence_type in LEGACY_ABSENCE_TYPES and not self.is_new():
            old = frappe.db.get_value(self.doctype, self.name,
                ['parent', 'employee', 'absence_type'], as_dict=True)
            if old and old.parent == self.parent and old.employee == self.employee and old.absence_type == self.absence_type:
                return
        super()._validate_selects()
