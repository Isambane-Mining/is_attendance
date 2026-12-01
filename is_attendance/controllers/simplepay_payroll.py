# Copyright (c) 2026, BuFf0k and contributors
"""Daily SimplePay payroll import: Salary Structures first, then Salary Slips.

The daily_long scheduler entry only enqueues the work, when SimplePay Settings "Import Payroll
Daily" is ticked: scheduled jobs are capped at the long queue's 1500 s default, which a backlog of
payslips (one SimplePay round trip each plus a leave-balance lookup) easily exceeds. The import
itself runs as its own long-queue job with IMPORT_TIMEOUT, deduplicated by job id so a slow run is
never doubled up.
Both imports are incremental and read-only against SimplePay: unchanged structures and
already-imported payslips are skipped, and each employee/payslip is committed on its own, so a
run cut short by the timeout resumes the next day. Per-employee/payslip problems go to
Error Log (they recur daily until fixed in SimplePay, so they don't fail the job); anything that
stops a step entirely fails the job so the RQ Job / Error Log shows it.
"""

import frappe
from rq.timeouts import JobTimeoutException

from is_attendance.controllers import simplepay, simplepay_slips, simplepay_structures

SETTINGS = "SimplePay Settings"
JOB_ID = "simplepay-payroll-daily-import"
IMPORT_TIMEOUT = 4 * 60 * 60


def sync_payroll_daily():
	"""daily_long scheduler entry: hands the import to its own long-running job."""
	settings = frappe.get_single(SETTINGS)
	if not settings.enabled or not settings.get("import_payroll_daily"):
		return {"skipped": "SimplePay payroll import disabled"}
	frappe.enqueue("is_attendance.controllers.simplepay_payroll.run_payroll_import", queue="long",
	               timeout=IMPORT_TIMEOUT, job_id=JOB_ID, deduplicate=True, enqueue_after_commit=True)
	return {"enqueued": JOB_ID}


def run_payroll_import():
	"""Salary Structures, then Salary Slips."""
	settings = frappe.get_single(SETTINGS)
	if not settings.enabled or not settings.get("import_payroll_daily"):
		return {"skipped": "SimplePay payroll import disabled"}
	result = {}
	for key, step in (("structures", simplepay_structures.import_structures),
	                  ("slips", simplepay_slips.import_slips)):
		try:
			outcome = step()
			frappe.db.commit()
		except JobTimeoutException:
			frappe.db.rollback()
			raise
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"SimplePay daily payroll import: {key} failed", message=frappe.get_traceback())
			raise simplepay.SimplePayError(f"SimplePay daily payroll import failed at {key} (see Error Log)")
		result[key] = {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in (outcome or {}).items()}
	return result
