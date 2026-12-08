# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from is_attendance.controllers import approval_stage


class ISApprovalStage(Document):
	"""Electronic sign-off of one IR document (see is_attendance.controllers.approval_stage).

	Created and kept in step by the source document's own events; submitted and cancelled with it.
	"""

	def validate(self):
		self.required_count = sum(1 for row in self.signatories if row.status != "Not Required")
		self.approved_count = sum(1 for row in self.signatories if row.status == "Approved")
		if self.docstatus == 0:
			if any(row.status == "Rejected" for row in self.signatories):
				self.status = "Rejected"  # stays blocked until HR restarts approvals
			else:
				self.status = "Approved" if approval_stage.all_signed(self) else "Open"

	def before_submit(self):
		if not self.flags.from_source_document:
			frappe.throw(_("An Approval Stage is submitted by submitting {0} {1}.").format(
				_(self.reference_doctype), self.reference_name))
		pending = approval_stage.pending_labels(self)
		if pending:
			frappe.throw(_("Approvals still outstanding: {0}").format(", ".join(pending)))
		self.status = "Completed"

	def before_cancel(self):
		if not self.flags.from_source_document:
			frappe.throw(_("An Approval Stage is cancelled by cancelling {0} {1}.").format(
				_(self.reference_doctype), self.reference_name))
		self.status = "Cancelled"
