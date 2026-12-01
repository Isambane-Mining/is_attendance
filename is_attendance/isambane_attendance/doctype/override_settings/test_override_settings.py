# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from is_attendance.controllers.simplepay_slips import leave_details
from is_attendance.overrides.leave_application import processed_dates

SETTINGS = "Override Settings"
LWP = "_Test IS Override LWP"
PAID = "_Test IS Override Paid"
SLIP = "_Test IS Override Slip"
UNAUTHORISED = "is.override.unauthorised@example.invalid"
AUTHORISED = "is.override.authorised@example.invalid"


class TestOverrideSettings(IntegrationTestCase):
	"""Leave Application salary-processing override. Everything created here is rolled back."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.employee = frappe.db.get_value("Employee", {"status": "Active"}, "name")
		company = frappe.db.get_value("Employee", cls.employee, "company")
		for name, lwp in ((LWP, 1), (PAID, 0)):
			if not frappe.db.exists("Leave Type", name):
				frappe.get_doc({"doctype": "Leave Type", "leave_type_name": name, "is_lwp": lwp}).insert()
		# A submitted Salary Slip for January 2026 (raw row: the slip's own controller is irrelevant here).
		frappe.db.sql("""insert into `tabSalary Slip` (name, creation, modified, owner, modified_by, docstatus,
			employee, company, start_date, end_date, posting_date, status, currency, exchange_rate)
			values (%s, now(), now(), 'Administrator', 'Administrator', 1, %s, %s, '2026-01-01', '2026-01-31',
			'2026-01-31', 'Submitted', 'ZAR', 1)""", (SLIP, cls.employee, company))
		for user, roles in ((UNAUTHORISED, ["HR User"]), (AUTHORISED, ["HR User", "HR Manager"])):
			if not frappe.db.exists("User", user):
				frappe.get_doc({"doctype": "User", "email": user, "first_name": user.split("@")[0],
				                "send_welcome_email": 0, "user_type": "System User"}).insert(ignore_permissions=True)
			frappe.get_doc("User", user).add_roles(*roles)
			frappe.clear_cache(user=user)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _settings(self, enabled, roles=()):
		settings = frappe.get_single(SETTINGS)
		settings.allow_leave_after_salary_processing = enabled
		settings.set("salary_processing_override_roles", [{"role": r} for r in roles])
		settings.save()

	def _leave(self, leave_type=LWP, from_date="2026-01-10", to_date="2026-01-12"):
		return frappe.get_doc({"doctype": "Leave Application", "employee": self.employee, "leave_type": leave_type,
		                       "from_date": from_date, "to_date": to_date})

	def test_disabled_keeps_standard_hrms_error(self):
		self._settings(0)
		with self.assertRaises(frappe.ValidationError):
			self._leave().validate_salary_processed_days()

	def test_enabled_without_role_allows_any_user_with_warning(self):
		self._settings(1)
		frappe.set_user(UNAUTHORISED)
		doc = self._leave()
		frappe.clear_messages()
		doc.validate_salary_processed_days()
		self.assertTrue(doc.flags.salary_processing_overridden)
		self.assertTrue(any("Salary has already been processed" in str(m) for m in frappe.local.message_log))

	def test_enabled_with_roles_refuses_user_without_any(self):
		self._settings(1, ["HR Manager", "System Manager"])
		frappe.set_user(UNAUTHORISED)
		with self.assertRaises(frappe.ValidationError):
			self._leave().validate_salary_processed_days()

	def test_enabled_with_roles_allows_user_with_one(self):
		self._settings(1, ["System Manager", "HR Manager"])
		frappe.set_user(AUTHORISED)
		doc = self._leave()
		doc.validate_salary_processed_days()
		self.assertTrue(doc.flags.salary_processing_overridden)

	def test_unprocessed_period_is_untouched(self):
		self._settings(0)
		doc = self._leave(from_date="2026-03-10", to_date="2026-03-12")
		doc.validate_salary_processed_days()
		self.assertFalse(doc.flags.salary_processing_overridden)

	def test_paid_leave_type_never_blocked(self):
		# HRMS only applies the check to Leave Without Pay types; the override must not change that.
		self._settings(0)
		doc = self._leave(leave_type=PAID)
		doc.validate_salary_processed_days()
		self.assertFalse(doc.flags.salary_processing_overridden)

	def test_disabling_clears_roles_and_duplicates_are_dropped(self):
		self._settings(1, ["HR Manager", "HR Manager"])
		self.assertEqual([r.role for r in frappe.get_single(SETTINGS).salary_processing_override_roles], ["HR Manager"])
		self._settings(0, ["HR Manager"])
		self.assertEqual(frappe.get_single(SETTINGS).salary_processing_override_roles, [])

	def test_processed_dates_for_simplepay_push(self):
		dates = ["2026-01-30", "2026-01-31", "2026-02-01", "2026-02-02"]
		self.assertEqual(processed_dates(self.employee, dates), {getdate("2026-01-30"), getdate("2026-01-31")})
		self.assertEqual(processed_dates(self.employee, ["2026-03-01"]), set())


class TestSlipLeaveDetails(IntegrationTestCase):
	def test_maps_balances_and_skips_unmapped_types(self):
		rows = leave_details({"1": {"value": 7.75, "label": None}, "2": {"value": 31.0, "label": None},
		                      "9": {"value": 5.0, "label": None}},
		                     "100", {("100", "1"): "Annual Leave", ("100", "2"): "Sick Leave"})
		self.assertEqual([(r["leave_type"], r["available_leaves"]) for r in rows],
		                 [("Annual Leave", 7.75), ("Sick Leave", 31.0)])

	def test_no_rows_when_simplepay_has_no_leave_data(self):
		self.assertEqual(leave_details({"1": {"value": 0.0, "label": None}}, "100", {("100", "1"): "Annual Leave"}), [])
