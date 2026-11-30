# Copyright (c) 2026, BuFf0k and contributors
"""Employee-scoped access to payroll reports.

Script/query reports read payroll tables directly, so the Salary Slip / Salary Structure
Assignment permission hooks (is_attendance.permissions) never apply to them. These wrappers
sit in front of Frappe's report endpoints (override_whitelisted_methods) and apply the same
rule before the report runs:

  - HR Manager (and Administrator): unchanged.
  - Everyone else, for a payroll report (one whose reference DocType is payroll data):
      * reports that filter by employee are forced to the user's own Employee record
        (asking for another employee is refused);
      * every other payroll report is refused, because it would show other employees' pay.

Non-payroll reports are untouched. Nothing in HRMS or Frappe is modified.
"""

import json

import frappe
from frappe import _
from frappe.core.doctype.prepared_report import prepared_report as frappe_prepared_report
from frappe.desk import query_report as frappe_query_report

from is_attendance.permissions import _payroll_full_access

# A report is payroll data when its reference DocType is one of these.
PAYROLL_REPORT_DOCTYPES = {
	"Salary Slip",
	"Salary Structure Assignment",
	"Salary Structure",
	"Payroll Entry",
	"Additional Salary",
}

# Payroll reports whose server-side query honours an "employee" filter (verified per report),
# so they can be narrowed to the user's own record instead of being refused.
EMPLOYEE_FILTER_REPORTS = {
	"Employee CTC Break-up",
	"Income Tax Computation",
	"Retirement Fund Deductions",
	"Salary Register",
}


def _own_employees(user):
	return frappe.get_all("Employee", filters={"user_id": user}, pluck="name", order_by="creation asc")


def _base_report(report_name):
	"""(name, ref_doctype) of the report, following a saved custom report to its source."""
	report = frappe.db.get_value("Report", report_name, ["name", "ref_doctype", "reference_report", "report_type"],
	                             as_dict=True)
	if not report:
		return None
	if report.reference_report:
		base = frappe.db.get_value("Report", report.reference_report, ["name", "ref_doctype", "report_type"],
		                           as_dict=True)
		if base:
			return base
	return report


def _parse(filters):
	if filters in (None, ""):
		return frappe._dict()
	if isinstance(filters, str):
		filters = json.loads(filters)
	return frappe._dict(filters) if isinstance(filters, dict) else filters


def enforce(report_name, filters):
	"""Return the filters to run `report_name` with for the current user, or raise PermissionError."""
	user = frappe.session.user
	report = _base_report(report_name)
	if not report or report.ref_doctype not in PAYROLL_REPORT_DOCTYPES or report.report_type == "Report Builder":
		return filters  # not payroll, or a Report Builder view already filtered by the permission hooks
	if _payroll_full_access(user):
		return filters
	if report.name not in EMPLOYEE_FILTER_REPORTS:
		frappe.throw(_("Only an HR Manager can run the {0} report").format(report.name), frappe.PermissionError)
	own = _own_employees(user)
	if not own:
		frappe.throw(_("You are not linked to an Employee record"), frappe.PermissionError)
	parsed = _parse(filters)
	if not isinstance(parsed, dict):
		frappe.throw(_("Unsupported filters for the {0} report").format(report.name), frappe.PermissionError)
	requested = parsed.get("employee")
	if requested and requested not in own:
		frappe.throw(_("You can only run the {0} report for your own Employee record").format(report.name),
		             frappe.PermissionError)
	parsed["employee"] = requested or own[0]
	return parsed


def _strip_other_employees(result):
	"""Defence in depth: drop any row that still names another employee."""
	if not isinstance(result, dict) or _payroll_full_access(frappe.session.user):
		return result
	own = set(_own_employees(frappe.session.user))
	rows = result.get("result")
	if isinstance(rows, list):
		result["result"] = [row for row in rows if not (isinstance(row, dict) and row.get("employee")
		                                                  and row["employee"] not in own)]
	return result


@frappe.whitelist()
def run(report_name, filters=None, user=None, ignore_prepared_report=False, custom_columns=None,
        is_tree=False, parent_field=None, are_default_filters=True, js_filters=None):
	filters = enforce(report_name, filters)
	result = frappe_query_report.run(
		report_name=report_name, filters=filters, user=user, ignore_prepared_report=ignore_prepared_report,
		custom_columns=custom_columns, is_tree=is_tree, parent_field=parent_field,
		are_default_filters=are_default_filters, js_filters=js_filters,
	)
	if _base_report(report_name) and _base_report(report_name).ref_doctype in PAYROLL_REPORT_DOCTYPES:
		result = _strip_other_employees(result)
	return result


@frappe.whitelist()
def export_query():
	form = frappe.local.form_dict
	if form.get("report_name"):
		enforced = enforce(form.report_name, form.get("filters"))
		form["filters"] = json.dumps(enforced) if isinstance(enforced, dict) else enforced
	return frappe_query_report.export_query()


@frappe.whitelist()
def make_prepared_report(report_name, filters=None):
	return frappe_prepared_report.make_prepared_report(report_name, enforce(report_name, filters))
