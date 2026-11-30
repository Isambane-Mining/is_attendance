# Copyright (c) 2026, BuFf0k and contributors
"""Turn off "Depends On Payment Days" on SimplePay-managed Salary Components.

align_salary_components_with_simplepay gained this setting after it had already run on
some sites, and patches only run once. SimplePay pro-rates partial periods itself, and HRMS
rejects formula rows (percentage provident fund) on payment-day-dependent components, which
made the Salary Structure import fail for those employees. Only this one field is changed;
components outside the SimplePay data file (e.g. Opencast Allowance) are left alone.
"""

import frappe

from is_attendance.patches.align_salary_components_with_simplepay import COMPONENT, load_data


def execute():
	if not frappe.db.exists("DocType", COMPONENT):
		return
	names = [spec["name"] for spec in load_data()["components"]]
	existing = frappe.get_all(COMPONENT, filters={"name": ["in", names], "depends_on_payment_days": 1}, pluck="name")
	for name in existing:
		frappe.db.set_value(COMPONENT, name, "depends_on_payment_days", 0)
	if existing:
		print(f"  depends_on_payment_days cleared on {len(existing)} SimplePay components")
