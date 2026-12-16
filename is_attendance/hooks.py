app_name = "is_attendance"
app_title = "Attendance"
app_publisher = "BuFf0k"
app_description = "Attendance Management and Integration Tool"
app_email = "buff0k@gmail.com"
app_license = "mit"
app_logo_url = "/assets/is_attendance/images/is-logo.svg"
app_home = "/desk/is-attendance"
required_apps = ["frappe/hrms", "buff0k/frappe_sign"]
add_to_apps_screen = [
	{
		"name": app_name,
		"logo": "/assets/is_attendance/images/is-logo.svg",
		"title": app_title,
		"route": app_home,
	}
]
fixtures = [
	{"dt": "Custom Field", "filters": [["name", "in", [
		"Employee Checkin-isa_branch",
		"Employee Checkin-isa_clocking_machine",
		"Employee Checkin-isa_import_doctype",
		"Employee Checkin-isa_import_reference",
		"Salary Structure-simplepay_employee",
		"Salary Structure-simplepay_setup_hash",
		"Salary Slip-simplepay_payslip_id",
	]]]},
	{"dt": "Custom DocPerm", "filters": [["parent", "=", "Employee Checkin"], ["role", "in", [
		"Production Area Manager",
		"Engineering Area Manager",
	]]]},
]
_APPROVAL = "is_attendance.controllers.approval_stage"
_APPROVAL_EVENTS = {
	"on_update": f"{_APPROVAL}.on_source_update",
	"before_submit": f"{_APPROVAL}.before_source_submit",
	"on_submit": f"{_APPROVAL}.on_source_submit",
	"on_cancel": f"{_APPROVAL}.on_source_cancel",
	"on_trash": f"{_APPROVAL}.on_source_trash",
}
ignore_links_on_delete = ["IS Approval Stage"]
doc_events = {
	"Contract of Employment": dict(_APPROVAL_EVENTS),
	"Status Change Form": dict(_APPROVAL_EVENTS),
	"Termination Form": dict(_APPROVAL_EVENTS),
	"Job Requisition": {
		"validate": f"{_APPROVAL}.validate_source",
		"on_update": _APPROVAL_EVENTS["on_update"],
		"on_trash": _APPROVAL_EVENTS["on_trash"],
	},
	"Employee Checkin": {
		"after_insert": "is_attendance.controllers.attendance_sync.on_employee_checkin",
	},
	"Leave Application": {
		"validate": "is_attendance.controllers.simplepay_balances.update_application_payroll_balance",
		"on_update": _APPROVAL_EVENTS["on_update"],
		"before_submit": [
			_APPROVAL_EVENTS["before_submit"],
			"is_attendance.controllers.simplepay_balances.before_submit",
		],
		"on_submit": [
			"is_attendance.controllers.attendance_sync.on_leave_application_change",
			"is_attendance.controllers.simplepay.on_submit",
			_APPROVAL_EVENTS["on_submit"],
		],
		"on_cancel": [
			"is_attendance.controllers.attendance_sync.on_leave_application_change",
			"is_attendance.controllers.simplepay.on_cancel",
			_APPROVAL_EVENTS["on_cancel"],
		],
		"on_trash": _APPROVAL_EVENTS["on_trash"],
		"on_update_after_submit": "is_attendance.controllers.attendance_sync.on_leave_application_change",
	},
}
scheduler_events = {
	"daily": [
		"is_attendance.controllers.attendance_sync.enqueue_daily_sync",
		"is_attendance.controllers.watch_group_digest.send_daily_watch_group_digests",
		"is_attendance.controllers.approval_stage.enqueue_daily_tracking",
		"is_attendance.controllers.approval_stage.send_daily_reminders",
	],
	"daily_long": [
		"is_attendance.controllers.simplepay_balances.sync_daily",
		"is_attendance.controllers.simplepay_payroll.sync_payroll_daily",
	],
	"monthly": [
		"is_attendance.controllers.watch_group_digest.send_monthly_watch_group_digests",
	],
	"cron": {
		"*/15 * * * *": [
			"is_attendance.controllers.clocking_import.recover_stalled_imports",
		],
		"0 0 * * 1": [
			"is_attendance.controllers.watch_group_digest.enqueue_weekly_watch_group_digests",
		],
	},
}
extend_doctype_class = {
	"Leave Application": ["is_attendance.overrides.leave_application.SalaryProcessingOverrideMixin"],
}
override_whitelisted_methods = {
	"frappe.desk.query_report.run": "is_attendance.report_security.run",
	"frappe.desk.query_report.export_query": "is_attendance.report_security.export_query",
	"frappe.core.doctype.prepared_report.prepared_report.make_prepared_report": "is_attendance.report_security.make_prepared_report",
}
permission_query_conditions = {
	"Employee Checkin": "is_attendance.permissions.employee_checkin_permission_query_conditions",
	"Clocking Adjustment": "is_attendance.permissions.clocking_adjustment_permission_query_conditions",
	"Salary Slip": "is_attendance.permissions.salary_slip_permission_query_conditions",
	"Salary Structure Assignment": "is_attendance.permissions.salary_structure_assignment_permission_query_conditions",
	"Salary Structure": "is_attendance.permissions.salary_structure_permission_query_conditions",
}
has_permission = {
	"Employee Checkin": "is_attendance.permissions.employee_checkin_has_permission",
	"Clocking Adjustment": "is_attendance.permissions.clocking_adjustment_has_permission",
	"Salary Slip": "is_attendance.permissions.salary_slip_has_permission",
	"Salary Structure Assignment": "is_attendance.permissions.salary_structure_assignment_has_permission",
	"Salary Structure": "is_attendance.permissions.salary_structure_has_permission",
}
doctype_js = {
	"SimplePay Settings": "public/js/simplepay_settings.js",
	"Leave Application": "public/js/simplepay_leave_application.js",
}

# Frappe requires these hooks for list/direct-read restrictions, including app-owned
# DocTypes. Role grants remain native; handlers only narrow branch access.
# See docs/employee_absence_architecture.md before changing either entry point.
permission_query_conditions["Employee Absence"] = "is_attendance.isambane_attendance.doctype.employee_absence.permissions.permission_query"
has_permission["Employee Absence"] = "is_attendance.isambane_attendance.doctype.employee_absence.permissions.has_permission"
