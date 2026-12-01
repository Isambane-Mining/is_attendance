# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

SETTINGS = "Override Settings"


class OverrideSettings(Document):
	def validate(self):
		if not self.allow_leave_after_salary_processing:
			self.salary_processing_override_role = None


def leave_after_salary_processing_allowed(user: str | None = None) -> bool:
	"""True when the Leave Application salary-processing override is on and `user` may use it."""
	if not frappe.db.get_single_value(SETTINGS, "allow_leave_after_salary_processing"):
		return False
	role = frappe.db.get_single_value(SETTINGS, "salary_processing_override_role")
	return not role or role in frappe.get_roles(user or frappe.session.user)
