# Copyright (c) 2026, BuFf0k and contributors
"""Electronic approvals (IS Approval Stage) only track documents created from the moment this version
is migrated: older open documents keep the existing process. Sets Override Settings'
approval_tracking_start once; never moves a date that is already set."""

import frappe
from frappe.utils import now_datetime

from is_attendance.controllers.approval_stage import tracking_start


def execute():
	# Not get_single_value: it reports an empty Datetime as datetime(1, 1, 1).
	if not tracking_start():
		frappe.db.set_single_value("Override Settings", "approval_tracking_start", now_datetime())
