# Copyright (c) 2026, BuFf0k and contributors
"""Read-only import of SimplePay pay setups into native HRMS Salary Structures.

SimplePay templates are not used (no employee has profile_mappings), so each mapped
employee gets their own Salary Structure built from their SimplePay calculations, plus a
Salary Structure Assignment. Re-running is idempotent: an unchanged setup is skipped, a
changed setup gets a new structure version and a new assignment. SimplePay is only read.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_first_day, getdate

from is_attendance.controllers import simplepay
from is_attendance.controllers.simplepay_balances import _configured_pairs

SETTINGS = "SimplePay Settings"
STRUCTURE = "Salary Structure"
ASSIGNMENT = "Salary Structure Assignment"
JOB_NAME = "simplepay-salary-structure-import"
LOCK_KEY = "simplepay-salary-structure-import"

TABLE_FOR_TYPE = {"Earning": "earnings", "Deduction": "deductions", "Employer Contribution": "employer_contributions"}

# SimplePay system calculations -> the output lines they put on a payslip.
# Calculations not listed here (week_hours, rfi, ...) configure SimplePay and carry no pay line.
PROVIDENT_LINES = ("provident_fund_employee", "provident_fund_employer", "provident_fund_benefit")


class SetupError(Exception):
	"""An employee's SimplePay setup can't be expressed as a Salary Structure."""


def _str(value):
	return str(value).strip() if value is not None else ""


def _amount(value):
	try:
		return flt(value)
	except (TypeError, ValueError):
		return 0.0


def _line_index(settings):
	"""(client, output line code) and (client, SimplePay item) -> mapped Salary Component."""
	by_line, by_item = {}, {}
	for row in settings.remuneration_mappings or []:
		if not row.salary_component:
			continue
		client = _str(row.simplepay_client_id)
		by_line[(client, _str(row.simplepay_account))] = row.salary_component
		if _str(row.simplepay_source) == "custom_item":
			by_item[(client, _str(row.simplepay_calculation))] = row.salary_component
	return by_line, by_item


def _components():
	return {c.name: c for c in frappe.get_all("Salary Component", fields=[
		"name", "type", "salary_component_abbr", "do_not_include_in_total", "statistical_component",
		"depends_on_payment_days", "is_tax_applicable", "do_not_include_in_accounts"])}


def build_rows(calculations, client_id, by_line, by_item, components):
	"""Translate SimplePay calculations into Salary Structure rows.

	Returns ({table: [row, ...]}, base_amount, notes). Raises SetupError when a calculation that
	carries pay has no mapped Salary Component.
	"""
	rows = {table: [] for table in TABLE_FOR_TYPE.values()}
	notes = []

	def component_for_line(code):
		name = by_line.get((client_id, code))
		if not name:
			raise SetupError(f"SimplePay line {code} (client {client_id}) has no mapped Salary Component")
		return name

	def add(name, amount=None, formula=None):
		meta = components.get(name)
		if not meta:
			raise SetupError(f"Salary Component {name} does not exist")
		row = {
			"salary_component": name,
			"abbr": meta.salary_component_abbr,
			"amount": flt(amount) if formula is None else 0,
			"amount_based_on_formula": 1 if formula else 0,
			"formula": formula or "",
			"depends_on_payment_days": meta.depends_on_payment_days,
			"is_tax_applicable": meta.is_tax_applicable,
			"do_not_include_in_total": meta.do_not_include_in_total,
			"statistical_component": meta.statistical_component,
			"do_not_include_in_accounts": meta.do_not_include_in_accounts,
		}
		rows[TABLE_FOR_TYPE[meta.type]].append(row)

	basic_component = None
	base = 0.0
	# Basic first: percentage-based calculations (provident fund) are formulas on it.
	ordered = sorted(calculations, key=lambda c: 0 if c.get("system_type") == "basic_salary" else 1)
	for calc in ordered:
		inputs = calc.get("inputs") or {}
		item = _str(calc.get("calculation_def_id") or calc.get("system_type"))
		if item.isdigit():
			name = by_item.get((client_id, item))
			if not name:
				raise SetupError(f"SimplePay item {item} (client {client_id}) has no mapped Salary Component")
			amount = _amount(inputs.get("amount"))
			if not inputs:
				notes.append(f"{name}: no amount in SimplePay setup (once-off item), not in structure")
			elif amount:
				add(name, amount)
		elif item == "basic_salary":
			amount = _amount(inputs.get("fixed_amount"))
			if not amount:
				notes.append("Basic Salary: no fixed amount in SimplePay setup")
				continue
			basic_component = component_for_line("basic_salary")
			base = amount
			add(basic_component, amount)
		elif item == "provident_fund":
			employee_line, employer_line, benefit_line = (component_for_line(c) for c in PROVIDENT_LINES)
			if _str(inputs.get("fixed_or_percentage")) == "percentage":
				if not basic_component:
					# No basic to take a percentage of: SimplePay itself calculates nothing.
					notes.append("Provident fund: percentage of Basic Salary, but no Basic Salary in setup, not in structure")
					continue
				abbr = components[basic_component].salary_component_abbr
				employee = f"{abbr} * {flt(inputs.get('percentage_employee')) / 100:g}"
				employer = f"{abbr} * {flt(inputs.get('percentage_employer')) / 100:g}"
				add(employee_line, formula=employee)
				add(employer_line, formula=employer)
				add(benefit_line, formula=employer)
			else:
				employee, employer = _amount(inputs.get("fixed_amount_employee")), _amount(inputs.get("fixed_amount_employer"))
				if employee:
					add(employee_line, employee)
				if employer:
					add(employer_line, employer)
					add(benefit_line, employer)
		elif item == "tax_over_deduction":
			amount = _amount(inputs.get("per_period"))
			if amount:
				add(component_for_line("tax_over_deduction"), amount)
		elif item == "travel_allowance":
			amount = _amount(inputs.get("fixed_allowance"))
			if _str(inputs.get("fixed")) == "true" and amount:
				add(component_for_line("travel_allowance_fixed_and_costs"), amount)
			elif any(_str(inputs.get(k)) == "true" for k in ("expenses", "per_km", "petrol_card")):
				notes.append("Travel allowance: reimbursive/petrol-card parts are per payslip, not in structure")

	# Basic first so percentage formulas resolve after it.
	rows["earnings"].sort(key=lambda r: 0 if r["salary_component"] == basic_component else 1)
	return rows, base, notes


def fingerprint(rows):
	payload = {table: sorted((r["salary_component"], round(r["amount"], 2), r["formula"]) for r in items)
	           for table, items in rows.items()}
	return hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def _current_assignment(employee):
	return frappe.db.get_value(ASSIGNMENT, {"employee": employee, "docstatus": 1},
	                           ["name", "salary_structure", "from_date"], as_dict=True, order_by="from_date desc")


def _structure_name(number, employee_name):
	base = f"SP {number} - {employee_name}"[:130]
	name, version = base, 1
	while frappe.db.exists(STRUCTURE, name):
		version += 1
		name = f"{base} v{version}"
	return name


def _import_employee(directory_name, employee, sp_id, client_id, context):
	by_line, by_item, components = context["by_line"], context["by_item"], context["components"]
	calculations = simplepay._request("GET", f"employees/{int(sp_id)}/calculations")
	if not isinstance(calculations, list):
		raise SetupError("Unexpected SimplePay calculations response")
	rows, base, notes = build_rows(calculations, client_id, by_line, by_item, components)
	# Employer-only setups (e.g. a company-paid benefit with no pay) are valid: their payslips have
	# no income but still carry the employer contribution.
	if not any(rows.values()):
		raise SetupError("Nothing to import from the SimplePay setup; " + "; ".join(notes))
	digest = fingerprint(rows)

	current = _current_assignment(employee)
	if current:
		source, current_digest = frappe.db.get_value(STRUCTURE, current.salary_structure,
		                                             ["simplepay_employee", "simplepay_setup_hash"])
		if not source:
			return "skipped", f"has a manual Salary Structure ({current.salary_structure})", notes
		if current_digest == digest:
			return "unchanged", current.salary_structure, notes

	emp = frappe.db.get_value("Employee", employee, ["employee_name", "company", "date_of_joining", "relieving_date"],
	                          as_dict=True)
	if current:
		from_date = max(get_first_day(getdate()), add_days(current.from_date, 1))
		# SimplePay zeroes a leaver's setup; that's not a pay change to version.
		if emp.relieving_date and getdate(emp.relieving_date) < from_date:
			return "unchanged", f"{current.salary_structure} (left {emp.relieving_date}; later setup changes ignored)", notes
	else:
		from_date = emp.date_of_joining or get_first_day(getdate())
	number = frappe.db.get_value("SimplePay Employee", directory_name, "employee_number") or employee
	structure = frappe.get_doc({
		"doctype": STRUCTURE,
		"__newname": _structure_name(number, emp.employee_name),
		"company": emp.company,
		"is_active": "Yes",
		"payroll_frequency": "Monthly",
		"currency": frappe.get_cached_value("Company", emp.company, "default_currency"),
		"simplepay_employee": directory_name,
		"simplepay_setup_hash": digest,
		**rows,
	})
	structure.insert(ignore_permissions=True)
	structure.submit()

	assignment = frappe.get_doc({
		"doctype": ASSIGNMENT,
		"employee": employee,
		"salary_structure": structure.name,
		"company": emp.company,
		"currency": structure.currency,
		"from_date": from_date,
		"base": base,
	})
	assignment.insert(ignore_permissions=True)
	assignment.submit()
	return ("updated" if current else "created"), structure.name, notes


def import_structures():
	"""Create or version a Salary Structure + Assignment for every mapped SimplePay employee."""
	settings = frappe.get_single(SETTINGS)
	if not settings.enabled:
		return {"skipped": "SimplePay disabled"}
	by_line, by_item = _line_index(settings)
	context = {"by_line": by_line, "by_item": by_item, "components": _components()}
	result = {"created": [], "updated": [], "unchanged": 0, "skipped": [], "failed": [], "notes": {}}
	with frappe.cache().lock(LOCK_KEY, timeout=3600, blocking_timeout=1):
		for directory_name, employee, sp_id, client_id in _configured_pairs(settings):
			try:
				status, detail, notes = _import_employee(directory_name, employee, sp_id, client_id, context)
				frappe.db.commit()
			except Exception as exc:
				frappe.db.rollback()
				if not isinstance(exc, (SetupError, simplepay.SimplePayError)):
					frappe.log_error(title=f"SimplePay structure import failed: {employee}",
					                 message=frappe.get_traceback())
				result["failed"].append({"employee": employee, "error": str(exc)[:300]})
				continue
			if status == "unchanged":
				result["unchanged"] += 1
			else:
				result[status].append({"employee": employee, "detail": detail})
			if notes:
				result["notes"][employee] = notes
	if result["failed"]:
		frappe.log_error(title="SimplePay structure import: some employees failed",
		                 message=json.dumps(result["failed"], indent=1))
	return result


@frappe.whitelist()
def queue_structure_import():
	simplepay._require_payroll_access()
	if not frappe.get_single(SETTINGS).enabled:
		frappe.throw(_("Enable SimplePay first"))
	frappe.enqueue("is_attendance.controllers.simplepay_structures.import_structures", queue="long",
	               timeout=3600, enqueue_after_commit=True, job_name=JOB_NAME)
	return {"queued": True}
