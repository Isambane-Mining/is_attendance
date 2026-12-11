import frappe
from frappe.model.document import Document


class EmployeeOperatorAvailability(Document):
    def validate(self):
        # Only the parent lifecycle validates manual totals, categories and submission.
        frappe.throw('Edit child rows through the parent Employee Absence document.', frappe.PermissionError)

    before_insert = validate
    before_update_after_submit = validate
    on_trash = validate
