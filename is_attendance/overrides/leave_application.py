# Copyright (c) 2026, BuFf0k and contributors
"""Leave Application extension (hooks.extend_doctype_class).

Configurable bypass of HRMS's validate_salary_processed_days(), which refuses a Leave Without
Pay application whose dates fall in a period with a submitted Salary Slip. With Override
Settings > "Allow Leave After Salary Processing" on, an authorised user can capture such
historic leave: a non-blocking warning is shown instead of the error, every other Leave
Application validation still runs, and no Salary Slip is touched. Off (the default), or for an
unauthorised user, HRMS behaves exactly as standard.

Frappe places extend_doctype_class mixins ahead of the controller in the MRO, so this composes
with ir's override_doctype_class (ZALeaveApplication) and super() reaches HRMS unchanged.
"""

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.utils import formatdate, getdate

from is_attendance.isambane_attendance.doctype.override_settings.override_settings import (
	leave_after_salary_processing_allowed,
)


def processed_salary_slip(employee, leave_type, from_date, to_date):
	"""(start, end) of the submitted Salary Slip that makes HRMS refuse this leave, else None.

	Same rule as HRMS LeaveApplication.validate_salary_processed_days: Leave Without Pay types
	only, a submitted slip containing either the from or the to date."""
	if not (employee and leave_type and from_date and to_date):
		return None
	if not frappe.db.get_value("Leave Type", leave_type, "is_lwp"):
		return None
	slip = frappe.qb.DocType("Salary Slip")
	row = (
		frappe.qb.from_(slip)
		.select(slip.start_date, slip.end_date)
		.where(
			(slip.docstatus == 1)
			& (slip.employee == employee)
			& (((slip.start_date <= to_date) & (to_date <= slip.end_date))
			   | ((slip.start_date <= from_date) & (from_date <= slip.end_date)))
		)
		.orderby(slip.creation, order=Order.desc)
		.limit(1)
	).run()
	return tuple(row[0]) if row else None


def processed_dates(employee, dates):
	"""The subset of `dates` covered by a submitted Salary Slip of `employee` (payroll already
	processed, i.e. already handled in SimplePay)."""
	dates = {getdate(d) for d in dates or []}
	if not employee or not dates:
		return set()
	periods = frappe.get_all("Salary Slip", filters={
		"employee": employee, "docstatus": 1,
		"start_date": ["<=", max(dates)], "end_date": [">=", min(dates)],
	}, fields=["start_date", "end_date"])
	return {d for d in dates if any(p.start_date <= d <= p.end_date for p in periods)}


class SalaryProcessingOverrideMixin:
	def validate_salary_processed_days(self):
		processed = processed_salary_slip(self.employee, self.leave_type, self.from_date, self.to_date)
		if processed and leave_after_salary_processing_allowed():
			self.flags.salary_processing_overridden = True
			frappe.msgprint(
				_("Salary has already been processed for the period {0} to {1}. This leave is being recorded "
				  "under Override Settings; the existing Salary Slip is not changed or recalculated, and dates "
				  "already processed are not sent to SimplePay.").format(
					formatdate(processed[0]), formatdate(processed[1])),
				title=_("Salary Already Processed"),
				indicator="orange",
			)
			return
		return super().validate_salary_processed_days()
