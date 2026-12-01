# Copyright (c) 2026, BuFf0k and contributors
"""Read-only import of finalised SimplePay payslips into submitted HRMS Salary Slips.

SimplePay is the payroll of record, so its figures are copied exactly. The slips are written
as submitted records without running Salary Slip validate/submit: HRMS (and IR's override)
would otherwise recalculate every line from the structure and recompute PAYE/UIF/SDL. As a
consequence no payslip emails, loan repayments or benefit-ledger entries are produced.

A payslip is only imported when every money line maps to a Salary Component and the lines
reconcile to SimplePay's own totals; otherwise it is reported and skipped. Each slip stores
the SimplePay payslip ID (unique), so re-running only adds payslips not yet imported.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, add_months, date_diff, flt, get_first_day, get_last_day, getdate, money_in_words

from is_attendance.controllers import simplepay
from is_attendance.controllers.simplepay_balances import _balanced_payload, _configured_pairs
from is_attendance.controllers.simplepay_mapping import (
	MAPPABLE_LINE_TYPES, TOTAL_CODES, _nonzero, _str, account_code, payslip_lines,
)

SETTINGS = "SimplePay Settings"
SLIP = "Salary Slip"
ID_FIELD = "simplepay_payslip_id"
JOB_NAME = "simplepay-salary-slip-import"
LOCK_KEY = "simplepay-salary-slip-import"
TOLERANCE = 0.01

TABLE_FOR_TYPE = {"Earning": "earnings", "Deduction": "deductions", "Employer Contribution": "employer_contributions"}


class SlipError(Exception):
	"""A SimplePay payslip that can't be imported faithfully."""


def period_for(end_date):
	"""Monthly SimplePay period ending on end_date (month-end or a fixed day such as the 25th)."""
	end = getdate(end_date)
	start = get_first_day(end) if end == getdate(get_last_day(end)) else add_days(add_months(end, -1), 1)
	return getdate(start), end


def _section_total(detail, section):
	for code, amount in detail.get(section) or []:
		if _str(code) == "total":
			return flt(amount)
	return 0.0


def _sub_total(detail, code):
	for line_code, amount in detail.get("sub_total") or []:
		if _str(line_code) == code:
			return flt(amount)
	return None


def _nett_pay(detail):
	for code, amount in detail.get("grand_total") or []:
		if _str(code) == "nett_pay":
			return flt(amount)
	raise SlipError("Payslip has no nett_pay")


def build_slip_rows(detail, client_id, mapping, catalogue, components):
	"""SimplePay payslip lines -> {table: [Salary Detail row]} plus SimplePay's totals.

	mapping: (client, code) -> Salary Component; catalogue: code -> SimplePay line type
	for this client; components: name -> Salary Component meta.
	"""
	amounts = {}
	for code, amount in payslip_lines(detail):
		if not _nonzero(amount):
			continue
		line_type = catalogue.get(code)
		if line_type is None:
			raise SlipError(f"Line {code} is not in SimplePay's catalogue for client {client_id}")
		if line_type not in MAPPABLE_LINE_TYPES:
			continue  # informational (e.g. retirement_deduction), never money on the slip
		component = mapping.get((client_id, code))
		if not component:
			raise SlipError(f"Line {code} ({line_type}) has no mapped Salary Component")
		amounts[component] = amounts.get(component, 0.0) + flt(amount)

	rows = {table: [] for table in TABLE_FOR_TYPE.values()}
	for name, amount in amounts.items():
		meta = components[name]
		rows[TABLE_FOR_TYPE[meta.type]].append({
			"salary_component": name,
			"abbr": meta.salary_component_abbr,
			"amount": flt(amount, 2),
			"default_amount": flt(amount, 2),
			"depends_on_payment_days": 0,
			"is_tax_applicable": meta.is_tax_applicable,
			"do_not_include_in_total": meta.do_not_include_in_total,
			"statistical_component": meta.statistical_component,
			"do_not_include_in_accounts": meta.do_not_include_in_accounts,
			"variable_based_on_taxable_salary": meta.variable_based_on_taxable_salary,
		})

	def total(table):
		return flt(sum(r["amount"] for r in rows[table]
		               if not (r["do_not_include_in_total"] or r["statistical_component"])), 2)

	gross, deductions, net = total("earnings"), total("deductions"), _nett_pay(detail)
	# SimplePay gross = income + allowances (its sub_total gross_earnings when present).
	simplepay_gross = _sub_total(detail, "gross_earnings")
	if simplepay_gross is None:
		simplepay_gross = flt(_section_total(detail, "income") + _section_total(detail, "allowance"), 2)
	checks = (("gross", gross, simplepay_gross),
	          ("deductions", deductions, _section_total(detail, "deduction")),
	          ("net", flt(gross - deductions, 2), net))
	for label, ours, theirs in checks:
		if abs(ours - theirs) > TOLERANCE:
			raise SlipError(f"{label} {ours:.2f} does not reconcile to SimplePay {theirs:.2f}")
	return rows, gross, deductions, net


def _components():
	return {c.name: c for c in frappe.get_all("Salary Component", fields=[
		"name", "type", "salary_component_abbr", "do_not_include_in_total", "statistical_component",
		"is_tax_applicable", "do_not_include_in_accounts", "variable_based_on_taxable_salary"])}


def _catalogues(clients):
	result = {}
	for cid in sorted(clients):
		payload = simplepay._request("GET", f"clients/{int(cid)}/items_and_outputs")
		result[cid] = {account_code(a): _str(a.get("account_type"))
		               for a in (payload or {}).get("accounts") or [] if isinstance(a, dict)}
	return result


def _write_submitted(doc):
	"""Persist a submitted Salary Slip exactly as given: naming, defaults and timestamps as a
	normal insert, but no validate/submit controller methods (no HRMS/IR recalculation)."""
	doc._set_defaults()
	doc.set_user_and_timestamp()
	doc.set_new_name()
	doc.set_parent_in_children()
	doc.docstatus = 1
	for child in doc.get_all_children():
		child.docstatus = 1
	doc.db_insert()
	for child in doc.get_all_children():
		child.db_insert()
	doc.add_comment("Info", _("Imported from SimplePay payslip {0} (read-only copy; not recalculated)").format(
		doc.get(ID_FIELD)))


def leave_details(balances, client_id, leave_types):
	"""SimplePay leave balances (as at the slip's period end) -> Salary Slip Leave rows.

	Only leave types mapped in SimplePay Settings are included; the balance is SimplePay's
	closing balance, the figure SimplePay prints on its payslip. When SimplePay reports zero for
	every type it has no leave record for the date (e.g. before take-on), so no rows are added
	rather than zeros that would look like real balances."""
	rows = []
	for type_id, item in balances.items():
		leave_type = leave_types.get((client_id, _str(type_id)))
		if not leave_type or item.get("value") is None:
			continue
		rows.append({"leave_type": leave_type, "available_leaves": flt(item["value"]),
		             "total_allocated_leaves": 0, "expired_leaves": 0, "used_leaves": 0, "pending_leaves": 0})
	if not any(r["available_leaves"] for r in rows):
		return []
	return sorted(rows, key=lambda r: r["leave_type"])


def _import_payslip(slip, employee, client_id, context, sp_id=None):
	detail = simplepay._request("GET", f"payslips/{int(slip['id'])}")
	rows, gross, deductions, net = build_slip_rows(detail, client_id, context["mapping"],
	                                               context["catalogues"][client_id], context["components"])
	if net < 0:
		raise SlipError(f"Negative net pay {net:.2f}")
	start, end = period_for(slip["date"])
	emp = context["employees"][employee]
	structure = frappe.db.get_value("Salary Structure Assignment",
	                                {"employee": employee, "docstatus": 1},
	                                "salary_structure", order_by="from_date desc")
	if not structure:
		raise SlipError("Employee has no Salary Structure Assignment (import structures first)")
	currency = frappe.get_cached_value("Company", emp.company, "default_currency")
	days = date_diff(end, start) + 1
	leave_rows = []
	if sp_id and context.get("leave_types"):
		balances = _balanced_payload(simplepay._request(
			"GET", f"employees/{int(sp_id)}/leave_balances", params={"date": end.isoformat()}))
		leave_rows = leave_details(balances, client_id, context["leave_types"])
	doc = frappe.get_doc({
		"doctype": SLIP,
		ID_FIELD: _str(slip["id"]),
		"employee": employee,
		"employee_name": emp.employee_name,
		"department": emp.department,
		"designation": emp.designation,
		"branch": emp.branch,
		"company": emp.company,
		"posting_date": end,
		"start_date": start,
		"end_date": end,
		"payroll_frequency": "Monthly",
		"salary_structure": structure,
		"currency": currency,
		"exchange_rate": 1,
		"total_working_days": days,
		"payment_days": days,
		"status": "Submitted",
		"gross_pay": gross, "base_gross_pay": gross,
		"total_deduction": deductions, "base_total_deduction": deductions,
		"net_pay": net, "base_net_pay": net,
		"rounded_total": net, "base_rounded_total": net,
		"total_in_words": money_in_words(net, currency),
		"base_total_in_words": money_in_words(net, currency),
		"leave_details": leave_rows,
		**rows,
	})
	_write_submitted(doc)
	return doc.name


def import_slips(employees=None):
	"""Import every finalised SimplePay payslip of every mapped employee not yet imported.

	employees: optional list of Employee names to limit the run to."""
	settings = frappe.get_single(SETTINGS)
	if not settings.enabled:
		return {"skipped": "SimplePay disabled"}
	if not frappe.get_meta(SLIP).has_field(ID_FIELD):
		frappe.throw(_("Salary Slip is missing the {0} field; run bench migrate").format(ID_FIELD))
	pairs = _configured_pairs(settings)
	if employees:
		wanted = set(frappe.parse_json(employees) if isinstance(employees, str) else employees)
		pairs = [p for p in pairs if p[1] in wanted]
	mapping = {(_str(r.simplepay_client_id), _str(r.simplepay_account)): r.salary_component
	           for r in settings.remuneration_mappings or [] if r.salary_component}
	employees = {e.name: e for e in frappe.get_all("Employee", filters={"name": ["in", [p[1] for p in pairs] or [""]]},
	             fields=["name", "employee_name", "company", "department", "designation", "branch"])}
	existing = set(frappe.get_all(SLIP, filters={ID_FIELD: ["is", "set"]}, pluck=ID_FIELD))
	result = {"imported": 0, "already_imported": 0, "drafts_skipped": 0, "failed": []}
	with frappe.cache().lock(LOCK_KEY, timeout=4 * 60 * 60, blocking_timeout=1):
		leave_types = {(_str(r.get("simplepay_client_id")), _str(r.simplepay_type_id)): r.leave_type
		               for r in settings.leave_types or [] if r.enabled and r.leave_type}
		context = {"mapping": mapping, "employees": employees, "components": _components(),
		           "catalogues": _catalogues({p[3] for p in pairs}), "leave_types": leave_types}
		for _directory, employee, sp_id, client_id in pairs:
			try:
				listing = simplepay._request("GET", f"employees/{int(sp_id)}/payslips")
			except Exception as exc:
				result["failed"].append({"employee": employee, "payslip": None, "error": str(exc)[:300]})
				continue
			slips = [e.get("payslip", e) for e in (listing if isinstance(listing, list) else []) if isinstance(e, dict)]
			# Oldest first, so each employee's slip numbers follow the pay periods.
			for slip in sorted(slips, key=lambda s: (_str(s.get("date")), _str(s.get("id")))):
				if not slip.get("id") or not slip.get("date"):
					continue
				if not slip.get("finalised"):
					result["drafts_skipped"] += 1
					continue
				if _str(slip["id"]) in existing:
					result["already_imported"] += 1
					continue
				try:
					_import_payslip(slip, employee, client_id, context, sp_id)
					frappe.db.commit()
					existing.add(_str(slip["id"]))
					result["imported"] += 1
				except Exception as exc:
					frappe.db.rollback()
					if not isinstance(exc, (SlipError, simplepay.SimplePayError)):
						frappe.log_error(title=f"SimplePay slip import failed: {employee} / {slip['id']}",
						                 message=frappe.get_traceback())
					result["failed"].append({"employee": employee, "payslip": slip["id"], "date": slip["date"],
					                         "error": str(exc)[:300]})
	if result["failed"]:
		frappe.log_error(title="SimplePay slip import: some payslips were not imported",
		                 message=json.dumps(result["failed"], indent=1, default=str))
	return result


@frappe.whitelist()
def queue_slip_import():
	simplepay._require_payroll_access()
	if not frappe.get_single(SETTINGS).enabled:
		frappe.throw(_("Enable SimplePay first"))
	frappe.enqueue("is_attendance.controllers.simplepay_slips.import_slips", queue="long",
	               timeout=4 * 60 * 60, enqueue_after_commit=True, job_name=JOB_NAME)
	return {"queued": True}
