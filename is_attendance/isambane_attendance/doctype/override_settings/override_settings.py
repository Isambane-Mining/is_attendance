# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

SETTINGS = "Override Settings"
OVERRIDE_ROLES_FIELD = "salary_processing_override_roles"


class OverrideSettings(Document):
	def validate(self):
		if not self.allow_leave_after_salary_processing:
			self.set(OVERRIDE_ROLES_FIELD, [])
		seen = set()
		for row in list(self.get(OVERRIDE_ROLES_FIELD) or []):
			if not row.role or row.role in seen:
				self.remove(row)
			seen.add(row.role)


def leave_after_salary_processing_allowed(user: str | None = None) -> bool:
	"""True when the Leave Application salary-processing override is on and `user` may use it:
	any user when no roles are listed, otherwise a user holding at least one listed role."""
	if not frappe.db.get_single_value(SETTINGS, "allow_leave_after_salary_processing"):
		return False
	roles = set(frappe.get_all("Has Role", filters={"parent": SETTINGS, "parenttype": SETTINGS,
	                                                 "parentfield": OVERRIDE_ROLES_FIELD}, pluck="role"))
	return not roles or bool(roles & set(frappe.get_roles(user or frappe.session.user)))
