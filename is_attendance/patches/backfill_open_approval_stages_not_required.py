# Copyright (c) 2026, BuFf0k and contributors
"""_sync_signatories() now defaults new signatory rows to Not Required instead of Pending (see
approval_stage.py) - every IS Approval Stage created before this change is stuck with Pending
rows nobody was ever assigned to (confirmed live: every one of 341 open stages, zero approvals
ever completed). One-off: set every still-Pending signatory on every still-open (docstatus 0)
stage to Not Required, so its source document's own submission is no longer blocked on
approvals nobody can ever give. Rejected/Approved rows are left untouched."""

import frappe

STAGE = "IS Approval Stage"


def execute():
	for name in frappe.get_all(STAGE, filters={"docstatus": 0}, pluck="name"):
		stage = frappe.get_doc(STAGE, name)
		changed = False
		for row in stage.signatories:
			if row.status == "Pending":
				row.status = "Not Required"
				changed = True
		if changed:
			stage.flags.ignore_permissions = True
			stage.save()
			frappe.db.commit()
