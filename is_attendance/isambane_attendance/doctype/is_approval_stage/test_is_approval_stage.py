# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import json
import os
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from is_attendance.controllers import approval_stage as a

# Works on the lab's real drafts; no generated Employee/Branch/... test records.
IGNORE_TEST_RECORD_DEPENDENCIES = ["Employee", "Branch", "Company", "Print Format", "Frappe Sign Profile", "User", "DocType"]

SOURCE = "Leave Application"
USERS = (("isa.manager@example.com", "Mandla Manager", ["HR Manager"]),
         ("isa.signer@example.com", "Sizwe Signer", ["HR User"]),
         ("isa.other@example.com", "Olwethu Other", ["HR User"]))


def _set_aside(doctype, name):
	"""Hide a document's real stage from the code under test (database only, undone by the rollback),
	so tests build their own stage and never replace or delete a real stage's PDF on disk."""
	existing = a._stage_for(doctype, name)
	if existing:
		frappe.db.set_value(a.STAGE, existing, "docstatus", 2, update_modified=False)


def _track_from(value):
	"""Tracking window for the test (rolled back): the lab's documents predate the real start."""
	frappe.db.set_single_value("Override Settings", "approval_tracking_start", value)


def _fresh_stage(doctype, name, created):
	"""A new, rendered stage for doctype/name; its files are listed in created for cleanup."""
	_set_aside(doctype, name)
	a.on_source_update(frappe.get_doc(doctype, name), render=False)
	stage_name = a._stage_for(doctype, name)
	created.append(stage_name)
	a.render_stage(stage_name)
	return stage_name


def _require(stage, *rows):
	"""Flip rows from their Not-Required default back to Pending - the "Require" action a
	manager takes on the Approvals page for the signatories that actually apply to this
	document. Caller must already be signed in as a manager."""
	for row in rows:
		a.set_not_required(stage.name, row.name, 0)


def _test_file_urls(stage_names):
	return frappe.get_all("File", filters={"attached_to_doctype": a.STAGE, "attached_to_name": ["in", stage_names or [""]]},
	                      pluck="file_url")


def _remove_orphans(urls):
	"""After the rollback: delete PDFs written by the tests that no File record points to any more.

	Frappe de-duplicates identical content, so a test render of a document can share a real stage's
	file: only files nothing references after the rollback are removed.
	"""
	for url in set(urls):
		if frappe.db.exists("File", {"file_url": url}):
			continue
		path = frappe.get_site_path(url.lstrip("/"))
		if os.path.exists(path):
			os.remove(path)


class TestISApprovalStage(IntegrationTestCase):
	"""Approval Stage lifecycle on a real draft Leave Application. Rolled back afterwards."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		for email, full_name, roles in USERS:
			if not frappe.db.exists("User", email):
				frappe.get_doc({"doctype": "User", "email": email, "first_name": full_name, "send_welcome_email": 0,
				                "user_type": "System User"}).insert(ignore_permissions=True)
			frappe.get_doc("User", email).add_roles(*roles)
			if not frappe.db.exists("Frappe Sign Profile", {"user": email}):
				frappe.get_doc({"doctype": "Frappe Sign Profile", "user": email, "email": email, "full_name": full_name,
				                "signature_type": "Typed", "signature_text": full_name.split()[0], "active": 1,
				                "consent": 1}).insert(ignore_permissions=True)
		_track_from("2000-01-01 00:00:00")
		cls.extra_stages = []
		cls.source = frappe.get_doc(SOURCE, frappe.get_all(SOURCE, filters={"docstatus": 0}, pluck="name",
		                                                   order_by="creation desc", limit=1)[0])
		cls.stage_name = _fresh_stage(SOURCE, cls.source.name, cls.extra_stages)

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		urls = _test_file_urls(cls.extra_stages)
		super().tearDownClass()
		_remove_orphans(urls)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _new_stage(self, doctype=SOURCE):
		"""A fresh stage on the second-newest open document (the class stage uses the newest)."""
		name = frappe.get_all(doctype, filters=a._open_filters(doctype), pluck="name", order_by="creation desc",
		                      limit=2)[-1]
		return frappe.get_doc(a.STAGE, _fresh_stage(doctype, name, self.__class__.extra_stages))

	def stage(self):
		return frappe.get_doc(a.STAGE, self.stage_name)

	def test_stage_follows_signing_field_settings(self):
		stage = self.stage()
		labels = [f.column_label for f in a._signing_fields(SOURCE)]
		self.assertEqual([r.column_label for r in stage.signatories], labels)
		cells = json.loads(stage.cell_map)
		self.assertEqual(len(cells), len(labels))
		for column in cells.values():
			self.assertIn(str(a.ROW_KINDS["Signature"]), column)
		self.assertTrue(stage.document and stage.document_sha256)

	def test_rerender_keeps_signatory_row_names(self):
		"""The page addresses rows by name: a render finishing after it loaded must not rename them."""
		stage = self._new_stage()
		before = [(r.name, r.column_label) for r in stage.signatories]
		frappe.set_user(USERS[0][0])
		a.set_not_required(stage.name, stage.signatories[-1].name, 1)
		frappe.set_user("Administrator")
		a.render_stage(stage.name)
		after = frappe.get_doc(a.STAGE, stage.name)
		self.assertEqual([(r.name, r.column_label) for r in after.signatories], before)
		self.assertEqual(after.signatories[-1].status, "Not Required")
		frappe.set_user(USERS[0][0])
		a.set_not_required(stage.name, before[0][0], 1)  # the row name the page had still works

	def test_reject_stops_signing_until_restart(self):
		stage = self._new_stage()
		first, second = stage.signatories[0], stage.signatories[1]
		frappe.set_user(USERS[0][0])
		_require(stage, first, second)
		a.assign(stage.name, first.name, USERS[1][0])
		a.assign(stage.name, second.name, USERS[2][0])
		a.set_sign_order(stage.name, second.name, 1)  # parallel: both due now
		frappe.set_user(USERS[1][0])
		with self.assertRaises(frappe.ValidationError):
			a.reject(stage.name, first.name, "  ")  # a reason is required
		with patch.object(a.frappe, "sendmail") as sendmail:
			summary = a.reject(stage.name, first.name, "Wrong start date")
		self.assertEqual(summary["status"], "Rejected")
		self.assertEqual(summary["rejected_by"][0]["reason"], "Wrong start date")
		self.assertLessEqual(sendmail.call_count, 1)  # the document's creator, unless that's the rejecter
		frappe.set_user(USERS[2][0])
		self.assertFalse(any(r["can_approve"] for r in summary["signatories"]))
		with self.assertRaises(frappe.ValidationError):
			a.approve(stage.name, second.name)  # nobody signs a rejected document
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			a.before_source_submit(frappe.get_doc(SOURCE, stage.reference_name))
		self.assertNotIn(stage.name, [s.name for s, _ in sum(a.pending_by_user().values(), [])])

		frappe.set_user(USERS[0][0])
		with patch.object(a, "_enqueue_render"):
			a.restart(stage.name)
		after = frappe.get_doc(a.STAGE, stage.name)
		self.assertEqual(after.status, "Open")
		self.assertEqual(after.signatories[0].status, "Pending")
		self.assertFalse(after.signatories[0].rejection_reason)

	def test_only_managers_assign_and_only_assignee_approves(self):
		row = self.stage().signatories[-1]
		frappe.set_user(USERS[1][0])
		with self.assertRaises(frappe.PermissionError):
			a.assign(self.stage_name, row.name, USERS[1][0])
		frappe.set_user(USERS[0][0])
		a.assign(self.stage_name, row.name, USERS[1][0])
		frappe.set_user(USERS[2][0])
		with self.assertRaises(frappe.PermissionError):
			a.approve(self.stage_name, row.name)
		self.assertEqual(a.get_stages()["stages"], [])
		with self.assertRaises(frappe.PermissionError):
			a.download_pdf(self.stage_name)

	def test_approve_stamps_replaces_pdf_and_gates_submit(self):
		stage = self.stage()
		frappe.set_user(USERS[0][0])
		_require(stage, stage.signatories[0])
		for row in stage.signatories[1:]:
			a.set_not_required(self.stage_name, row.name, 1)
		a.assign(self.stage_name, stage.signatories[0].name, USERS[1][0])
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			a.before_source_submit(frappe.get_doc(SOURCE, self.source.name))

		before = self.stage()
		frappe.set_user(USERS[1][0])
		mine = a.get_stages()["stages"]
		self.assertEqual([s["name"] for s in mine], [self.stage_name])
		a.approve(self.stage_name, before.signatories[0].name)
		with self.assertRaises(frappe.ValidationError):
			a.approve(self.stage_name, before.signatories[0].name)
		frappe.set_user("Administrator")
		# Not Required rows remain alongside the one real approval: a human submits the source
		# document themselves, the system doesn't do it for them (see _maybe_auto_submit_source()).
		self.assertEqual(frappe.db.get_value(SOURCE, self.source.name, "docstatus"), 0)

		after = self.stage()
		self.assertEqual(after.status, "Approved")
		self.assertEqual(after.signatories[0].status, "Approved")
		self.assertNotEqual(after.document, before.document)
		self.assertEqual(frappe.get_all("File", filters={"attached_to_doctype": a.STAGE,
		                                                 "attached_to_name": self.stage_name}, pluck="file_url"),
		                 [after.document])
		a.before_source_submit(frappe.get_doc(SOURCE, self.source.name))  # no longer blocked

		# A save after approval freezes the PDF and flags the change instead of re-rendering.
		a.on_source_update(frappe.get_doc(SOURCE, self.source.name))
		self.assertTrue(self.stage().source_changed)

		with self.assertRaises(frappe.ValidationError):
			self.stage().submit()  # only via the source document

	def test_documents_before_tracking_start_are_not_tracked(self):
		name = frappe.get_all(SOURCE, filters={"docstatus": 0}, pluck="name", order_by="creation desc", limit=3)[-1]
		_set_aside(SOURCE, name)
		_track_from(None)  # not set: nothing is tracked
		a.on_source_update(frappe.get_doc(SOURCE, name))
		self.assertIsNone(a._stage_for(SOURCE, name))
		_track_from("2999-01-01 00:00:00")  # document predates the start
		a.on_source_update(frappe.get_doc(SOURCE, name))
		self.assertIsNone(a._stage_for(SOURCE, name))
		with patch.object(a.frappe.db, "commit"):
			self.assertEqual(a._create_missing(SOURCE), 0)
		a.before_source_submit(frappe.get_doc(SOURCE, name))  # untracked: not gated
		_track_from("2000-01-01 00:00:00")

	def test_add_document_tracks_one_document_before_the_start(self):
		name = frappe.get_all(SOURCE, filters={"docstatus": 0}, pluck="name", order_by="creation desc", limit=4)[-1]
		_set_aside(SOURCE, name)
		_track_from("2999-01-01 00:00:00")  # document predates the start
		search = lambda: [r[0] for r in a.untracked_documents("Leave Application", "", "name", 0, 500,
		                                                       {"reference_doctype": SOURCE})]
		frappe.set_user(USERS[1][0])
		with self.assertRaises(frappe.PermissionError):
			a.track_document(SOURCE, name)
		frappe.set_user(USERS[0][0])
		self.assertIn(name, search())
		result = a.track_document(SOURCE, name)
		self.assertFalse(result["existing"])
		self.assertEqual(result["stage"], a._stage_for(SOURCE, name))
		stage = frappe.get_doc(a.STAGE, result["stage"])
		_require(stage, stage.signatories[0])  # require at least one row to prove it's actually gated
		self.assertNotIn(name, search())
		self.assertEqual(a.track_document(SOURCE, name), {"stage": result["stage"], "existing": True})
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			a.before_source_submit(frappe.get_doc(SOURCE, name))  # gated like any tracked document
		_track_from("2000-01-01 00:00:00")

	def test_cell_map_reads_marker_rectangles(self):
		from frappe.utils.pdf import get_pdf

		html, _clean, labels, _ = a._marked_html(self.stage())
		cells = a._cell_map(get_pdf(html), len(labels))
		for i, _label in enumerate(labels):
			box = cells[i][a.ROW_KINDS["Signature"]]
			self.assertGreater(box[3] - box[1], 20)  # width
			self.assertGreater(box[4] - box[2], 20)  # height

	def test_signing_order(self):
		stage = self._new_stage()
		first, second = stage.signatories[0], stage.signatories[1]
		frappe.set_user(USERS[0][0])
		_require(stage, first, second)
		for row in stage.signatories[2:]:
			a.set_not_required(stage.name, row.name, 1)
		a.assign(stage.name, first.name, USERS[2][0])
		a.assign(stage.name, second.name, USERS[1][0])
		frappe.set_user(USERS[1][0])
		self.assertFalse(next(r for s in a.get_stages()["stages"] if s["name"] == stage.name
		                      for r in s["signatories"] if r["name"] == second.name)["can_approve"])
		with self.assertRaises(frappe.ValidationError):
			a.approve(stage.name, second.name)  # waiting on the first signatory
		frappe.set_user(USERS[0][0])
		a.set_sign_order(stage.name, second.name, 1)  # same number: parallel
		frappe.set_user(USERS[1][0])
		a.approve(stage.name, second.name)
		frappe.set_user("Administrator")
		self.assertEqual([r.status for r in frappe.get_doc(a.STAGE, stage.name).signatories[:2]], ["Pending", "Approved"])

	def test_reminders_list_only_due_approvals(self):
		stage = self._new_stage()
		frappe.set_user(USERS[0][0])
		_require(stage, stage.signatories[0], stage.signatories[1])
		a.assign(stage.name, stage.signatories[0].name, USERS[1][0])
		a.assign(stage.name, stage.signatories[1].name, USERS[2][0])  # not due until the first signs
		frappe.set_user("Administrator")
		due = a.pending_by_user()
		self.assertIn(stage.name, [s.name for s, _row in due.get(USERS[1][0], [])])
		self.assertNotIn(stage.name, [s.name for s, _row in due.get(USERS[2][0], [])])
		with patch.object(a.frappe, "sendmail") as sendmail:
			a.send_daily_reminders()
		sent = {tuple(call.kwargs["recipients"]): call.kwargs for call in sendmail.call_args_list}
		self.assertIn(stage.reference_name, sent[(USERS[1][0],)]["message"])
		self.assertIn("/desk/is-approvals", sent[(USERS[1][0],)]["message"])

	def test_new_signatories_default_to_not_required(self):
		stage = self._new_stage()
		self.assertTrue(stage.signatories)
		self.assertTrue(all(row.status == "Not Required" for row in stage.signatories))
		self.assertEqual(stage.required_count, 0)
		# Nothing pending: a document nobody has opted any signatory into never blocks its own
		# submission.
		a.before_source_submit(frappe.get_doc(SOURCE, stage.reference_name))

	def test_full_approval_auto_submits_source(self):
		"""Every signatory genuinely Approved (none left Not Required): the source document
		submits itself, and - since this runs as a real HR User, not Administrator, which
		bypasses permission checks entirely - this is also what actually exercises the
		IS Approval Stage submit-permission fix (ignore_permissions on the internal
		stage.submit()/stage.cancel() calls)."""
		stage = self._new_stage()
		frappe.set_user(USERS[0][0])
		rows = stage.signatories
		_require(stage, *rows)
		for row in rows:
			a.assign(stage.name, row.name, USERS[1][0])
		frappe.set_user(USERS[1][0])
		for row in frappe.get_doc(a.STAGE, stage.name).signatories[:-1]:
			a.approve(stage.name, row.name)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(SOURCE, stage.reference_name, "docstatus"), 0)
		# Unrelated to approvals: Leave Application's own submit rules require a signed-form
		# attachment (ir/overrides/leave_application.py) and a status of Approved/Rejected
		# (hrms core) - satisfy both so submission only turns on what this test is actually about.
		frappe.db.set_value(SOURCE, stage.reference_name, "ir_attach_signed_leave_form", "test.pdf")
		frappe.db.set_value(SOURCE, stage.reference_name, "status", "Approved")
		last = frappe.get_doc(a.STAGE, stage.name).signatories[-1]
		frappe.set_user(USERS[1][0])
		a.approve(stage.name, last.name)  # the last approval: auto-submits the source document
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(SOURCE, stage.reference_name, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value(a.STAGE, stage.name, ["docstatus", "status"]), (1, "Completed"))


class TestJobRequisitionApproval(IntegrationTestCase):
	"""Job Requisition: no signature block in its print format, status-driven lifecycle."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		settings = frappe.get_single(a.SIGNING_SETTINGS)
		settings.signing_fields = [r for r in settings.signing_fields if r.source_doctype != "Job Requisition"]
		for label in ("Requesting Manager", "HR Manager", "Operations Manager"):
			settings.append("signing_fields", {"source_doctype": "Job Requisition", "column_label": label})
		settings.save(ignore_permissions=True)
		_track_from("2000-01-01 00:00:00")
		cls.created = []

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		urls = _test_file_urls(cls.created)
		super().tearDownClass()
		_remove_orphans(urls)

	def _requisition(self):
		names = frappe.get_all("Job Requisition", filters={"status": "Pending"}, pluck="name", limit=1)
		if not names:
			self.skipTest("no Pending Job Requisition on this site")
		return frappe.get_doc("Job Requisition", names[0])

	def test_signature_block_appended_and_status_gates(self):
		doc = self._requisition()
		name = _fresh_stage("Job Requisition", doc.name, self.created)
		stage = frappe.get_doc(a.STAGE, name)
		self.assertEqual([r.column_label for r in stage.signatories],
		                 ["Requesting Manager", "HR Manager", "Operations Manager"])
		self.assertEqual(len(json.loads(stage.cell_map)), 3)

		a.set_not_required(name, stage.signatories[0].name, 0)  # Require: the one row we approve below
		doc.status = "Open & Approved"
		with self.assertRaises(frappe.ValidationError):
			a.validate_source(doc)
		a.assign(name, stage.signatories[0].name, "Administrator")
		with patch.object(a, "_profile_for", return_value=frappe._dict(
				name=None, full_name="Admin", signature_image=None, signature_type="Typed", signature_text="Admin")):
			a.approve(name, frappe.get_doc(a.STAGE, name).signatories[0].name)
		a.validate_source(doc)  # every approval in: allowed
		a.on_source_update(doc)
		self.assertEqual(frappe.db.get_value(a.STAGE, name, ["docstatus", "status"]), (1, "Completed"))

	def test_closing_status_closes_stage_and_backfill_tracks_open(self):
		open_names = frappe.get_all("Job Requisition", filters=a._open_filters("Job Requisition"), pluck="name")
		for name in open_names:
			_set_aside("Job Requisition", name)
		before = set(frappe.get_all(a.STAGE, pluck="name"))
		with patch.object(a.frappe.db, "commit"):
			created = a._create_missing("Job Requisition")  # creates without rendering: no files
		new = [n for n in frappe.get_all(a.STAGE, filters={"reference_doctype": "Job Requisition"}, pluck="name")
		       if n not in before]
		self.created.extend(new)
		self.assertEqual(created, len(open_names))
		tracked = frappe.get_all(a.STAGE, filters={"name": ["in", new or [""]]}, pluck="reference_name")
		self.assertEqual(set(open_names), set(tracked))
		if open_names:
			doc = frappe.get_doc("Job Requisition", open_names[0])
			doc.status = "Rejected"
			a.on_source_update(doc)
			self.assertEqual(frappe.db.get_value(a.STAGE, a._stage_for("Job Requisition", doc.name), "status"), "Cancelled")
