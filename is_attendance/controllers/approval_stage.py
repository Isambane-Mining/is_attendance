# Copyright (c) 2026, BuFf0k and contributors

import hashlib
import io
import json

import frappe
from frappe import _
from frappe.utils import cint, escape_html, format_date, get_datetime, get_url, now_datetime, nowdate

STAGE = "IS Approval Stage"
SIGNATORY = "IS Approval Signatory"
MANAGER_ROLES = {"IR Officer", "HR Manager"}
SIGNING_SETTINGS = "IR Signing Field Settings"
ROW_KINDS = {"Name": 1, "Signature": 2, "Date": 3}
RENDER_TIMEOUT = 600
PAGE_ROUTE = "/desk/is-approvals"

SOURCES = {
	"Contract of Employment": {"employee_field": "employee"},
	"Status Change Form": {"employee_field": "employee"},
	"Termination Form": {"employee_field": "requested_for"},
	"Leave Application": {"employee_field": "employee"},
	"Job Requisition": {
		"employee_field": "requested_by",
		"status_field": "status",
		"open": ("Pending", "On Hold"),
		"approved": ("Open & Approved", "Filled"),
		"closed": ("Rejected", "Cancelled"),
	},
}
SOURCE_DOCTYPES = tuple(SOURCES)

def is_manager(user=None):
	return bool(MANAGER_ROLES & set(frappe.get_roles(user or frappe.session.user)))


def all_signed(stage):
	return not pending_labels(stage) and any(row.status == "Approved" for row in stage.signatories)


def pending_labels(stage):
	"""Signatories still outstanding: Pending, or Rejected (until HR restarts approvals)."""
	return [row.column_label for row in stage.signatories if row.status in ("Pending", "Rejected")]


def is_turn(stage, row):
	"""Every signatory with a lower Sign Order has approved (or isn't required)."""
	order = cint(row.sign_order)
	return all(other.status != "Pending" for other in stage.signatories if cint(other.sign_order) < order)


def _stage_for(doctype, name):
	return frappe.db.get_value(STAGE, {"reference_doctype": doctype, "reference_name": name, "docstatus": ["<", 2]})


def _signing_fields(doctype):
	return frappe.get_all("IR Signing Field", filters={"parent": SIGNING_SETTINGS, "parenttype": SIGNING_SETTINGS,
	                      "source_doctype": doctype}, fields=["group_heading", "column_label", "source_fieldname"],
	                      order_by="idx asc")


def _employee_details(doc):
	"""employee / employee_name / branch / company for the stage (company: the document's own, else the employee's)."""
	employee = doc.get(SOURCES[doc.doctype]["employee_field"])
	details = {}
	if employee:
		details = frappe.db.get_value("Employee", employee, ["name as employee", "employee_name", "branch", "company"],
		                              as_dict=True) or {}
	if doc.get("company"):
		details["company"] = doc.company
	return details


def _sha256(content):
	return hashlib.sha256(content).hexdigest()


def _tracked(doc):
	return doc.doctype in SOURCES and not doc.flags.ignore_approval_stage


def tracking_start():
	"""Documents created before this (Override Settings) are never tracked; empty = track nothing.

	Read raw from tabSingles: get_single_value turns an empty Datetime into datetime(1, 1, 1), which
	would mean "track everything".
	"""
	rows = frappe.db.sql("select value from `tabSingles` where doctype = 'Override Settings' and field = %s",
	                     ("approval_tracking_start",))
	value = rows[0][0] if rows else None
	return get_datetime(value) if value else None


def _in_tracking_window(doc):
	start = tracking_start()
	return bool(start) and get_datetime(doc.creation or now_datetime()) >= start


def _phase(doc):
	"""open / approved / closed / None (submitted or cancelled submittable documents)."""
	config = SOURCES[doc.doctype]
	field = config.get("status_field")
	if not field:
		return "open" if doc.docstatus == 0 else None
	status = doc.get(field)
	for phase in ("open", "approved", "closed"):
		if status in config[phase]:
			return phase
	return None


def _open_filters(doctype):
	config = SOURCES[doctype]
	if config.get("status_field"):
		return {config["status_field"]: ["in", list(config["open"])]}
	return {"docstatus": 0}


# ---------- source document events ----------


def on_source_update(doc, method=None, queue="short", render=True, force=False):
	"""force: create the stage even if the document predates the tracking start (Add Document)."""
	if not _tracked(doc):
		return
	phase = _phase(doc)
	if phase == "approved":
		_complete(doc)
		return
	if phase == "closed":
		_close(doc)
		return
	if phase != "open":
		return
	name = _stage_for(doc.doctype, doc.name)
	if not name:
		if not (force or _in_tracking_window(doc)) or not _signing_fields(doc.doctype):
			return
		stage = frappe.get_doc({"doctype": STAGE, "reference_doctype": doc.doctype, "reference_name": doc.name,
		                        **_employee_details(doc)})
		_sync_signatories(stage)
		stage.insert(ignore_permissions=True)
		if render:
			_enqueue_render(stage.name, queue)
		return
	stage = frappe.get_doc(STAGE, name)
	details = _employee_details(doc)
	changed = any(stage.get(k) != v for k, v in details.items()) or stage.status == "Cancelled"
	stage.update(details)
	if any(row.status == "Approved" for row in stage.signatories):
		if not stage.source_changed:
			stage.source_changed = 1
			changed = True
		if changed:
			stage.save(ignore_permissions=True)
		return
	if changed:
		stage.save(ignore_permissions=True)
	if render:
		_enqueue_render(stage.name, queue)


def _gate(doc):
	name = _stage_for(doc.doctype, doc.name)
	if not name:
		return  # documents from before electronic approval: unchanged process
	stage = frappe.get_doc(STAGE, name)
	if stage.docstatus == 0:
		pending = pending_labels(stage)
		if pending:
			frappe.throw(_("{0} can't be completed until every approval is received. Outstanding: {1}. See {2}.")
			             .format(_(doc.doctype), ", ".join(pending),
			                     f'<a href="{PAGE_ROUTE}?stage={stage.name}">{_("Approvals")}</a>'),
			             title=_("Approvals Outstanding"))


def before_source_submit(doc, method=None):
	if _tracked(doc):
		_gate(doc)


def validate_source(doc, method=None):
	"""Status-driven doctypes: moving into an approved status needs every approval."""
	if not _tracked(doc) or not SOURCES[doc.doctype].get("status_field"):
		return
	if _phase(doc) == "approved" and (doc.is_new() or doc.has_value_changed(SOURCES[doc.doctype]["status_field"])):
		_gate(doc)


def _complete(doc):
	name = _stage_for(doc.doctype, doc.name)
	if name:
		stage = frappe.get_doc(STAGE, name)
		if stage.docstatus == 0 and not pending_labels(stage):
			# from_source_document only bypasses before_submit()'s own guard - submit() still
			# runs Frappe's generic submit-permission check first, which no role is ever granted
			# on this doctype (System Manager included - see is_approval_stage.json), so without
			# ignore_permissions too this throws for every user, every time.
			stage.flags.from_source_document = True
			stage.flags.ignore_permissions = True
			stage.submit()


def _close(doc):
	name = _stage_for(doc.doctype, doc.name)
	if name and frappe.db.get_value(STAGE, name, "docstatus") == 0:
		frappe.db.set_value(STAGE, name, "status", "Cancelled")


def on_source_submit(doc, method=None):
	if _tracked(doc):
		_complete(doc)


def on_source_cancel(doc, method=None):
	if not _tracked(doc):
		return
	name = frappe.db.get_value(STAGE, {"reference_doctype": doc.doctype, "reference_name": doc.name, "docstatus": 1})
	if name:
		stage = frappe.get_doc(STAGE, name)
		stage.flags.from_source_document = True
		stage.flags.ignore_links = True
		stage.flags.ignore_permissions = True
		stage.cancel()


def on_source_trash(doc, method=None):
	if doc.doctype not in SOURCES:
		return
	for name in frappe.get_all(STAGE, filters={"reference_doctype": doc.doctype, "reference_name": doc.name,
	                                           "docstatus": 0}, pluck="name"):
		_delete_files(name)
		frappe.delete_doc(STAGE, name, ignore_permissions=True, force=True)

BACKFILL_TIMEOUT = 4 * 60 * 60


def enqueue_daily_tracking():
	"""Scheduler entry (daily): queue create_missing_stages_daily as its own long job - rendering a backlog
	takes far longer than a scheduled job is allowed to run."""
	frappe.enqueue("is_attendance.controllers.approval_stage.create_missing_stages_daily", queue="long",
	               timeout=BACKFILL_TIMEOUT, job_id="is-approval-backfill::all", deduplicate=True)


def create_missing_stages_daily():
	"""Scheduler (daily): a stage for every open source document that has none yet, then render every
	open stage still without a PDF (new ones, and any whose render failed before)."""
	for doctype in SOURCES:
		if _signing_fields(doctype):
			_create_missing(doctype)
	render_missing_pdfs()


def render_missing_pdfs():
	"""Render open stages without a PDF one after another in this job (never one queued job per stage:
	a large backlog overflows the queue)."""
	rendered = 0
	for name in frappe.get_all(STAGE, filters={"docstatus": 0, "status": "Open", "document": ["is", "not set"]},
	                           pluck="name", order_by="creation asc"):
		try:
			render_stage(name)
			frappe.db.commit()
			rendered += 1
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Approval Stage render failed: {name}")
	return rendered


@frappe.whitelist()
def create_missing_stages(reference_doctype=None):
	"""Queue the daily backfill now (IR Officer / HR Manager)."""
	_require_manager()
	if reference_doctype:
		_check_source_doctype(reference_doctype)
	frappe.enqueue("is_attendance.controllers.approval_stage._create_missing_for", queue="long", timeout=BACKFILL_TIMEOUT,
	               job_id=f"is-approval-backfill::{reference_doctype or 'all'}", deduplicate=True,
	               reference_doctype=reference_doctype)


def _create_missing_for(reference_doctype=None):
	if reference_doctype:
		_create_missing(reference_doctype)
		render_missing_pdfs()
	else:
		create_missing_stages_daily()


def _create_missing(reference_doctype):
	start = tracking_start()
	if not start:
		return 0
	tracked = set(frappe.get_all(STAGE, filters={"reference_doctype": reference_doctype, "docstatus": ["<", 2]},
	                             pluck="reference_name"))
	created = 0
	for name in frappe.get_all(reference_doctype, filters={**_open_filters(reference_doctype), "creation": [">=", start]},
	                           pluck="name", order_by="creation asc"):
		if name in tracked:
			continue
		try:
			on_source_update(frappe.get_doc(reference_doctype, name), render=False)
			frappe.db.commit()
			created += 1
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Approval Stage backfill failed: {reference_doctype} {name}")
	return created

def _check_source_doctype(reference_doctype):
	if reference_doctype not in SOURCES:
		frappe.throw(_("{0} isn't tracked by Approval Stages").format(reference_doctype))


@frappe.whitelist()
def track_document(reference_doctype, reference_name):
	"""Add Document (IR Officer / HR Manager): start electronic approval for one open document, whatever
	its creation date. Returns the stage (an existing one if the document is already tracked)."""
	_require_manager()
	_check_source_doctype(reference_doctype)
	doc = frappe.get_doc(reference_doctype, reference_name)
	doc.check_permission("read")
	existing = _stage_for(reference_doctype, reference_name)
	if existing and frappe.db.get_value(STAGE, existing, "status") != "Cancelled":
		return {"stage": existing, "existing": True}
	if _phase(doc) != "open":
		frappe.throw(_("{0} {1} is no longer open, so it can't be added to electronic approval.")
		             .format(_(reference_doctype), reference_name))
	if not _signing_fields(reference_doctype):
		frappe.throw(_("{0} has no signatories in {1}.").format(_(reference_doctype), _(SIGNING_SETTINGS)))
	on_source_update(doc, force=True)  # also revives a closed-then-reopened stage
	return {"stage": _stage_for(reference_doctype, reference_name), "existing": bool(existing)}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def untracked_documents(doctype, txt, searchfield, start, page_len, filters):
	"""Link search for Add Document: open documents of filters.reference_doctype without a stage."""
	_require_manager()
	reference_doctype = (filters or {}).get("reference_doctype")
	_check_source_doctype(reference_doctype)
	meta = frappe.get_meta(reference_doctype)
	employee_field = SOURCES[reference_doctype]["employee_field"]
	name_field = next((f for f in ("employee_name", "requested_by_name") if meta.has_field(f)), None)
	fields = ["name", employee_field] + ([name_field] if name_field else [])
	tracked = frappe.get_all(STAGE, filters={"reference_doctype": reference_doctype, "docstatus": ["<", 2],
	                                         "status": ["!=", "Cancelled"]}, pluck="reference_name")
	query_filters = dict(_open_filters(reference_doctype))
	if tracked:
		query_filters["name"] = ["not in", tracked]
	or_filters = {f: ["like", f"%{txt}%"] for f in fields} if txt else None
	return frappe.get_list(reference_doctype, filters=query_filters, or_filters=or_filters, fields=fields,
	                       order_by="creation desc", start=start, page_length=page_len, as_list=True)


def _previous_assignee(doctype, label, branch):
	"""The user last assigned to this slot of this doctype (same branch first)."""
	rows = frappe.db.sql(
		"""select sig.user from `tabIS Approval Signatory` sig
		join `tabIS Approval Stage` stage on stage.name = sig.parent
		where sig.parenttype = 'IS Approval Stage' and stage.reference_doctype = %s and sig.column_label = %s
			and ifnull(sig.user, '') != '' and stage.docstatus < 2
		order by (ifnull(stage.branch, '') = %s) desc, stage.creation desc limit 1""",
		(doctype, label, branch or ""))
	user = rows[0][0] if rows else None
	return user if user and frappe.db.get_value("User", user, "enabled") else None


def _sync_signatories(stage):
	"""Signatory rows follow IR Signing Field Settings (in print order), keeping users and order.

	A slot nobody was assigned to yet starts with whoever held it on the last document of this
	type (same branch preferred), so managers usually only confirm.

	New rows default to Not Required, not Pending: most signatories on most documents don't
	apply, and a manager opts specific ones back in (the "Require" button) for the ones that do -
	the reverse of making every document wait on five unassigned slots nobody has touched.
	"""
	# Existing rows are updated in place, never re-created: the page addresses rows by name, and a
	# render finishing after the page loaded must not invalidate the names it shows.
	previous = {(row.group_heading or "", row.column_label): row for row in stage.signatories}
	rows = []
	for position, field in enumerate(_signing_fields(stage.reference_doctype), 1):
		old = previous.get((field.group_heading or "", field.column_label))
		values = {
			"group_heading": field.group_heading, "column_label": field.column_label,
			"name_prefilled": 1 if field.source_fieldname else 0,
		}
		if old:
			old.update(values)
			old.sign_order = cint(old.sign_order) or position
			if old.status not in ("Pending", "Not Required", "Rejected"):
				old.status = "Pending"
			rows.append(old)
		else:
			rows.append(stage.append("signatories", {
				**values, "user": _previous_assignee(stage.reference_doctype, field.column_label, stage.branch),
				"sign_order": position, "status": "Not Required",
			}))
	stage.set("signatories", rows)
	for idx, row in enumerate(rows, 1):
		row.idx = idx

def _enqueue_render(stage_name, queue="short"):
	frappe.enqueue("is_attendance.controllers.approval_stage.render_stage", queue=queue, timeout=RENDER_TIMEOUT,
	               job_id=f"is-approval-render::{stage_name}", deduplicate=True, enqueue_after_commit=True,
	               stage_name=stage_name)


def _marker_colour(column, kind):
	# rgb(255, 255-kind, 254-column): indistinguishable from white, unique per cell.
	return 255, 255 - kind, 254 - column


_CELL = "border:1px solid #000;padding:6px 8px;vertical-align:top;"


def _signature_block_html(doc, fields):
	"""ir's sig-grid markup (groups, 4 columns per table) for a print format that has none."""
	parts = ['<div class="isa-sign-block" style="margin-top:18px;page-break-inside:avoid;">']
	groups = []
	for field in fields:
		if not groups or groups[-1][0] != (field.group_heading or ""):
			groups.append((field.group_heading or "", []))
		groups[-1][1].append(field)
	for heading, columns in groups:
		if heading:
			parts.append(f'<h4 style="margin:14px 0 6px;">{escape_html(heading)}</h4>')
		for start in range(0, len(columns), 4):
			chunk = columns[start:start + 4]
			width = round(100.0 / (len(chunk) + 1), 2)
			parts.append('<table class="sig-grid" style="width:100%;border-collapse:collapse;table-layout:fixed;'
			             'border:1px solid #000;margin:8px 0 14px;">')
			parts.append("<colgroup>" + f'<col style="width:{width}%">' * (len(chunk) + 1) + "</colgroup>")
			parts.append(f'<thead><tr><th style="{_CELL}background:#f5f5f5;"></th>' + "".join(
				f'<th style="{_CELL}background:#f5f5f5;text-align:center;font-weight:700;">{escape_html(c.column_label)}</th>'
				for c in chunk) + "</tr></thead><tbody>")
			for label in ("Name", "Signature", "Date"):
				cells = []
				for c in chunk:
					value = doc.get(c.source_fieldname) if label == "Name" and c.source_fieldname else ""
					height = "height:45px;" if label == "Signature" else ""
					cells.append(f'<td style="{_CELL}{height}">{escape_html(str(value or ""))}</td>')
				parts.append(f'<tr><td style="{_CELL}font-weight:600;">{label}</td>{"".join(cells)}</tr>')
			parts.append("</tbody></table>")
	parts.append("</div>")
	return "".join(parts)


def _marked_html(stage):
	"""(marked, clean, labels, print_format) print HTML of the stage's document.

	marked gives every signature-block cell its marker background and is only rendered to measure
	where the cells are; clean (identical layout, no markers) is the PDF people see and sign.
	"""
	from bs4 import BeautifulSoup

	doctype, name = stage.reference_doctype, stage.reference_name
	print_format = frappe.get_meta(doctype).default_print_format or None
	previous = frappe.flags.ignore_print_permissions
	frappe.flags.ignore_print_permissions = True
	try:
		html = frappe.get_print(doctype, name, print_format=print_format, as_pdf=False)
	finally:
		frappe.flags.ignore_print_permissions = previous
	soup = BeautifulSoup(html, "html.parser")
	if not soup.select("table.sig-grid"):
		block = BeautifulSoup(_signature_block_html(frappe.get_doc(doctype, name), _signing_fields(doctype)),
		                      "html.parser")
		containers = soup.select(".print-format") or [soup.body or soup]
		containers[-1].append(block)
	clean = str(soup)
	labels, column = [], 0
	for table in soup.select("table.sig-grid"):
		heads = [th.get_text(strip=True) for th in table.select("thead th")][1:]
		for tr in table.select("tbody tr"):
			cells = tr.find_all("td")
			kind = ROW_KINDS.get(cells[0].get_text(strip=True)) if cells else None
			if not kind:
				continue
			for offset, td in enumerate(cells[1:len(heads) + 1]):
				r, g, b = _marker_colour(column + offset, kind)
				td["style"] = f"{td.get('style') or ''};background-color:rgb({r},{g},{b})"
		labels += heads
		column += len(heads)
	if column > 250:
		frappe.throw(_("Too many signatories in the signature block ({0})").format(column))
	return str(soup), clean, labels, print_format


def _cell_map(pdf, columns):
	"""{column: {kind: [page, x0, top, x1, bottom, page_width, page_height]}} from the marker rectangles."""
	import pdfplumber

	cells = {}
	with pdfplumber.open(io.BytesIO(pdf)) as document:
		for page_no, page in enumerate(document.pages, 1):
			for rect in page.rects:
				colour = rect.get("non_stroking_color")
				if not isinstance(colour, (list, tuple)) or len(colour) != 3:
					continue
				r, g, b = (round(c * 255) for c in colour)
				kind, column = 255 - g, 254 - b
				if r != 255 or kind not in ROW_KINDS.values() or not 0 <= column < columns:
					continue
				box = [page_no, rect["x0"], rect["top"], rect["x1"], rect["bottom"], float(page.width), float(page.height)]
				existing = cells.setdefault(column, {}).get(kind)
				# A cell split across a page break: keep the larger part.
				if not existing or (box[4] - box[2]) > (existing[4] - existing[2]):
					cells[column][kind] = box
	return cells


def _page_count(pdf):
	from pypdf import PdfReader

	return len(PdfReader(io.BytesIO(pdf)).pages)


def render_stage(stage_name):
	"""Render the stage-0 PDF (no approvals yet) and record where every signatory's cells are."""
	from frappe.utils.pdf import get_pdf

	stage = frappe.get_doc(STAGE, stage_name)
	if stage.docstatus != 0 or any(row.status == "Approved" for row in stage.signatories):
		return
	_sync_signatories(stage)
	marked, clean, labels, print_format = _marked_html(stage)
	expected = [row.column_label for row in stage.signatories]
	if labels != expected:
		frappe.throw(_("{0} {1}: the print format's signature block ({2}) doesn't match IR Signing Field Settings ({3})")
		             .format(stage.reference_doctype, stage.reference_name, ", ".join(labels) or "-", ", ".join(expected)))
	measured = get_pdf(marked)
	cells = _cell_map(measured, len(labels))
	pdf = get_pdf(clean)
	if _page_count(pdf) != _page_count(measured):
		frappe.throw(_("The signing PDF's layout differs from the measured one; try again"))
	missing = [label for i, label in enumerate(labels) if 2 not in cells.get(i, {})]
	if missing:
		frappe.throw(_("Couldn't locate the signature cell of {0} in the rendered PDF").format(", ".join(missing)))
	stage.cell_map = json.dumps(cells)
	stage.print_format = print_format
	stage.rendered_on = now_datetime()
	_replace_pdf(stage, pdf, f"{stage.name}-unsigned.pdf")
	stage.source_changed = 0
	stage.save(ignore_permissions=True)


# ---------- files ----------


def _replace_pdf(stage, pdf, file_name):
	old = stage.document
	file = frappe.get_doc({"doctype": "File", "file_name": file_name, "attached_to_doctype": STAGE,
	                       "attached_to_name": stage.name, "attached_to_field": "document", "is_private": 1,
	                       "content": pdf})
	file.save(ignore_permissions=True)
	stage.document = file.file_url
	stage.document_sha256 = _sha256(pdf)
	if old and old != file.file_url:
		for name in frappe.get_all("File", filters={"file_url": old, "attached_to_doctype": STAGE,
		                                            "attached_to_name": stage.name}, pluck="name"):
			frappe.delete_doc("File", name, ignore_permissions=True, force=True)


def _delete_files(stage_name):
	for name in frappe.get_all("File", filters={"attached_to_doctype": STAGE, "attached_to_name": stage_name}, pluck="name"):
		frappe.delete_doc("File", name, ignore_permissions=True, force=True)


def _current_pdf_bytes(stage):
	from frappe_sign.utils.files import get_file_bytes

	if not stage.document:
		frappe.throw(_("The approval PDF for {0} {1} is still being generated; try again shortly.")
		             .format(_(stage.reference_doctype), stage.reference_name))
	return get_file_bytes(stage.document)


# ---------- stamping ----------


def _signature_image(profile):
	from frappe_sign.utils.files import get_file_bytes

	if profile.signature_image:
		return get_file_bytes(profile.signature_image)
	if profile.signature_type == "Typed" and profile.signature_text:
		from frappe_sign.api.signing import make_typed_signature_png

		return make_typed_signature_png(profile.signature_text, "signature")
	frappe.throw(_("Your Frappe Sign Profile has no saved signature. Add one before approving."))


def _profile_for(user):
	email = frappe.db.get_value("User", user, "email")
	names = frappe.get_all("Frappe Sign Profile", filters={"active": 1, "user": user}, pluck="name", order_by="modified desc")
	if not names and email:
		names = frappe.get_all("Frappe Sign Profile", filters={"active": 1, "email": email}, pluck="name",
		                       order_by="modified desc")
	if not names:
		frappe.throw(_("You need an active Frappe Sign Profile with your signature before you can approve. "
		               "Create one under Frappe Sign Profile."), title=_("No Signature"))
	return frappe.get_doc("Frappe Sign Profile", names[0])


def _fit_text(canvas, text, x, y, width, height, max_size=9, min_size=5):
	from reportlab.pdfbase.pdfmetrics import stringWidth

	size = max_size
	while size > min_size and stringWidth(text, "Helvetica", size) > width - 6:
		size -= 0.5
	canvas.setFillColorRGB(0, 0, 0)
	canvas.setFont("Helvetica", size)
	canvas.drawString(x + 3, y + max((height - size) / 2, 2), text)


def stamp(pdf, items):
	"""Overlay signature images / text onto pdf. items: (cell box, "image"|"text", value)."""
	from frappe_sign.utils.pdf_stamping import draw_image_contained
	from pypdf import PdfReader, PdfWriter
	from reportlab.pdfgen import canvas as rl_canvas

	reader, writer = PdfReader(io.BytesIO(pdf)), PdfWriter()
	by_page = {}
	for box, kind, value in items:
		by_page.setdefault(int(box[0]), []).append((box, kind, value))
	for page_no, page in enumerate(reader.pages, 1):
		if page_no in by_page:
			if page.rotation:
				page.transfer_rotation_to_content()
			width, height = float(page.mediabox.width), float(page.mediabox.height)
			buffer = io.BytesIO()
			canvas = rl_canvas.Canvas(buffer, pagesize=(width, height))
			for box, kind, value in by_page[page_no]:
				_, x0, top, x1, bottom, page_width, page_height = box
				# Cell boxes were measured on the same page; rescale in case of a different user unit.
				sx, sy = width / page_width, height / page_height
				x, w = x0 * sx, (x1 - x0) * sx
				h = (bottom - top) * sy
				y = height - bottom * sy
				if kind == "image":
					pad = min(3, w / 10, h / 10)
					draw_image_contained(canvas, value, x + pad, y + pad, w - 2 * pad, h - 2 * pad)
				else:
					_fit_text(canvas, value, x, y, w, h)
			canvas.save()
			page.merge_page(PdfReader(io.BytesIO(buffer.getvalue())).pages[0])
		writer.add_page(page)
	out = io.BytesIO()
	writer.write(out)
	return out.getvalue()


# ---------- page API ----------


def _load_stage(stage_name, for_update=False):
	if for_update:
		frappe.db.get_value(STAGE, stage_name, "name", for_update=True)
	return frappe.get_doc(STAGE, stage_name)


def _row(stage, row_name):
	for row in stage.signatories:
		if row.name == row_name:
			return row
	frappe.throw(_("{0} changed since this page was loaded. Refresh the page and try again.").format(stage.name),
	             title=_("Signatory not found"))


def _require_manager():
	if not is_manager():
		frappe.throw(_("Only an IR Officer or HR Manager can do this."), frappe.PermissionError)


def _require_open(stage):
	if stage.docstatus != 0 or stage.status == "Cancelled":
		frappe.throw(_("{0} is no longer open for approval.").format(stage.name))


def _can_view(stage, user=None):
	user = user or frappe.session.user
	return is_manager(user) or any(row.user == user for row in stage.signatories)


def _waiting_on(stage):
	"""Labels whose turn it is now (the lowest pending Sign Order)."""
	pending = [row for row in stage.signatories if row.status == "Pending"]
	if not pending:
		return []
	first = min(cint(row.sign_order) for row in pending)
	return [row for row in pending if cint(row.sign_order) == first]


def _stage_summary(stage, user):
	manager = is_manager(user)
	editable = stage.docstatus == 0 and stage.status != "Cancelled"
	signable = editable and stage.status != "Rejected" and bool(stage.document)
	rows = []
	for row in stage.signatories:
		turn = is_turn(stage, row)
		rows.append({
			"name": row.name, "group_heading": row.group_heading, "column_label": row.column_label,
			"user": row.user, "full_name": row.full_name or (frappe.utils.get_fullname(row.user) if row.user else None),
			"status": row.status, "approved_on": row.approved_on, "sign_order": cint(row.sign_order),
			"is_turn": row.status == "Pending" and turn, "is_mine": row.user == user,
			"rejected_on": row.rejected_on, "rejection_reason": row.rejection_reason,
			"can_approve": signable and row.status == "Pending" and row.user == user and turn,
			"can_assign": manager and editable and row.status != "Approved",
		})
	waiting = _waiting_on(stage)
	return {
		"name": stage.name, "reference_doctype": stage.reference_doctype, "reference_name": stage.reference_name,
		"employee": stage.employee, "employee_name": stage.employee_name, "branch": stage.branch,
		"company": stage.company, "status": stage.status, "docstatus": stage.docstatus, "required_count": stage.required_count,
		"approved_count": stage.approved_count, "source_changed": stage.source_changed,
		"has_pdf": bool(stage.document), "rendered_on": stage.rendered_on, "creation": stage.creation,
		"waiting_on": [{"label": r.column_label, "user": r.full_name or r.user} for r in waiting],
		"rejected_by": [{"label": r.column_label, "user": r.full_name or r.user, "reason": r.rejection_reason,
		                 "on": r.rejected_on} for r in stage.signatories if r.status == "Rejected"],
		"can_restart": manager and editable, "signatories": rows,
	}


STAGE_LIST_FIELDS = ["name", "reference_doctype", "reference_name", "employee", "employee_name", "branch", "company",
                     "status", "docstatus", "required_count", "approved_count", "source_changed", "document",
                     "rendered_on", "creation"]
SIGNATORY_LIST_FIELDS = ["name", "parent", "idx", "group_heading", "column_label", "user", "full_name", "status",
                         "approved_on", "sign_order", "rejected_on", "rejection_reason"]


def _load_for_list(names):
	"""Stages with their signatories in two queries (the page can list hundreds)."""
	if not names:
		return []
	stages = {row.name: row for row in frappe.get_all(STAGE, filters={"name": ["in", names]}, fields=STAGE_LIST_FIELDS,
	                                                   ignore_permissions=True)}
	for stage in stages.values():
		stage.signatories = []
	for row in frappe.get_all(SIGNATORY, filters={"parenttype": STAGE, "parent": ["in", names]},
	                          fields=SIGNATORY_LIST_FIELDS, order_by="idx asc", ignore_permissions=True):
		stages[row.parent].signatories.append(row)
	return [stages[name] for name in names if name in stages]


@frappe.whitelist()
def get_stages(include_approved=0, reference_doctype=None, search=None, stage=None, branch=None, company=None,
               employee=None, limit=500):
	"""Approval Stages for the Approvals page, ordered by employee, then document type and age.

	IR Officer / HR Manager: every open stage (plus approved and completed ones with include_approved).
	Anyone else: only stages with a signatory assigned to them that is still Pending
	(plus the ones they already approved, with include_approved); read-only apart from their own Approve.
	"""
	user = frappe.session.user
	manager = is_manager(user)
	include_approved = cint(include_approved)
	statuses = ["Open", "Rejected", "Approved", "Completed"] if include_approved else ["Open", "Rejected"]
	filters = {"status": ["in", statuses]}
	for field, value in (("reference_doctype", reference_doctype), ("branch", branch), ("company", company),
	                     ("employee", employee)):
		if value:
			filters[field] = value
	if stage:
		filters = {"name": stage}
	if not manager:
		row_status = ["Pending", "Approved", "Rejected"] if include_approved else ["Pending"]
		mine = frappe.get_all(SIGNATORY, filters={"parenttype": STAGE, "user": user, "status": ["in", row_status]},
		                      pluck="parent", distinct=True)
		if not mine or (stage and stage not in mine):
			return {"is_manager": False, "stages": [], "total": 0}
		if not stage:
			filters["name"] = ["in", mine]
	or_filters = None
	if search:
		like = f"%{search}%"
		or_filters = {"reference_name": ["like", like], "employee": ["like", like], "employee_name": ["like", like],
		              "branch": ["like", like], "name": ["like", like]}
	total = len(frappe.get_all(STAGE, filters=filters, or_filters=or_filters, pluck="name", ignore_permissions=True))
	names = frappe.get_all(STAGE, filters=filters, or_filters=or_filters, pluck="name", ignore_permissions=True,
	                       order_by="employee_name asc, employee asc, reference_doctype asc, creation asc",
	                       limit=cint(limit) or 500)
	stages = [_stage_summary(stage, user) for stage in _load_for_list(names)]
	employees = list({s["employee"] for s in stages if s["employee"]})
	designations = dict(frappe.get_all("Employee", filters={"name": ["in", employees]}, fields=["name", "designation"],
	                                   as_list=True, ignore_permissions=True)) if employees else {}
	for summary in stages:
		summary["designation"] = designations.get(summary["employee"])
	return {"is_manager": manager, "total": total, "stages": stages}


@frappe.whitelist()
def assign(stage_name, row_name, user=None):
	_require_manager()
	stage = _load_stage(stage_name, for_update=True)
	_require_open(stage)
	row = _row(stage, row_name)
	if row.status == "Approved":
		frappe.throw(_("{0} has already approved.").format(row.column_label))
	if user and not frappe.db.get_value("User", {"name": user, "enabled": 1}):
		frappe.throw(_("User {0} is not enabled").format(user))
	previous = row.user
	row.user = user or None
	row.full_name = frappe.utils.get_fullname(user) if user else None
	stage.save(ignore_permissions=True)
	if user and user != previous and row.status == "Pending" and is_turn(stage, row):
		_notify_turn(stage, [row])
	return _stage_summary(stage, frappe.session.user)


@frappe.whitelist()
def set_sign_order(stage_name, row_name, sign_order):
	"""Change a signatory's place in the signing order (rows with the same number sign in parallel)."""
	_require_manager()
	stage = _load_stage(stage_name, for_update=True)
	_require_open(stage)
	row = _row(stage, row_name)
	if row.status == "Approved":
		frappe.throw(_("{0} has already approved.").format(row.column_label))
	order = cint(sign_order)
	if order < 1:
		frappe.throw(_("Sign Order must be 1 or more"))
	before = {r.name for r in _waiting_on(stage)}
	row.sign_order = order
	stage.save(ignore_permissions=True)
	_notify_turn(stage, [r for r in _waiting_on(stage) if r.name not in before])
	return _stage_summary(stage, frappe.session.user)


@frappe.whitelist()
def set_not_required(stage_name, row_name, not_required=1):
	_require_manager()
	stage = _load_stage(stage_name, for_update=True)
	_require_open(stage)
	row = _row(stage, row_name)
	if row.status == "Approved":
		frappe.throw(_("{0} has already approved.").format(row.column_label))
	before = {r.name for r in _waiting_on(stage)}
	row.status = "Not Required" if cint(not_required) else "Pending"
	stage.save(ignore_permissions=True)
	_notify_turn(stage, [r for r in _waiting_on(stage) if r.name not in before])
	return _stage_summary(stage, frappe.session.user)


def _my_turn(stage, row_name, user):
	"""The signatory row the user may approve or reject now (else throw)."""
	_require_open(stage)
	if stage.status == "Rejected":
		frappe.throw(_("{0} was rejected; HR has to restart approvals first.").format(stage.name))
	row = _row(stage, row_name)
	if row.user != user:
		frappe.throw(_("This approval is assigned to someone else."), frappe.PermissionError)
	if row.status != "Pending":
		frappe.throw(_("{0} is already {1}.").format(row.column_label, _(row.status)))
	if not is_turn(stage, row):
		frappe.throw(_("It isn't your turn yet: waiting on {0}.").format(
			", ".join(r.column_label for r in _waiting_on(stage))))
	return row


@frappe.whitelist()
def reject(stage_name, row_name, reason):
	"""Decline to sign: blocks the whole document (nobody else can sign) until HR fixes it and restarts
	approvals. The reason goes on the document's timeline and to whoever created the document."""
	user = frappe.session.user
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Give a reason for rejecting."))
	stage = _load_stage(stage_name, for_update=True)
	row = _my_turn(stage, row_name, user)
	row.status = "Rejected"
	row.rejected_on = now_datetime()
	row.rejection_reason = reason
	stage.save(ignore_permissions=True)
	source = frappe.get_doc(stage.reference_doctype, stage.reference_name)
	source.add_comment("Info", _("Rejected electronically as {0} by {1}: {2}").format(
		row.column_label, frappe.utils.get_fullname(user), reason))
	_notify_rejected(stage, row, source.owner)
	return _stage_summary(stage, user)


@frappe.whitelist()
def approve(stage_name, row_name):
	"""Stamp the current user's signature, name and date into their cells and replace the PDF."""
	user = frappe.session.user
	stage = _load_stage(stage_name, for_update=True)
	row = _my_turn(stage, row_name, user)
	cells = json.loads(stage.cell_map or "{}")
	column = next((i for i, r in enumerate(stage.signatories) if r.name == row.name), None)
	slot = cells.get(str(column)) or {}
	if str(ROW_KINDS["Signature"]) not in slot:
		frappe.throw(_("The approval PDF has no signature cell for {0}; ask HR to restart approvals.")
		             .format(row.column_label))
	profile = _profile_for(user)
	items = [(slot[str(ROW_KINDS["Signature"])], "image", _signature_image(profile))]
	if not row.name_prefilled and str(ROW_KINDS["Name"]) in slot:
		items.append((slot[str(ROW_KINDS["Name"])], "text", profile.full_name or frappe.utils.get_fullname(user)))
	if str(ROW_KINDS["Date"]) in slot:
		items.append((slot[str(ROW_KINDS["Date"])], "text", format_date(nowdate())))
	pdf = stamp(_current_pdf_bytes(stage), items)
	_replace_pdf(stage, pdf, f"{stage.name}-{stage.approved_count + 1}.pdf")
	before = {r.name for r in _waiting_on(stage)}
	row.status = "Approved"
	row.approved_on = now_datetime()
	row.sign_profile = profile.name
	row.pdf_sha256 = stage.document_sha256
	stage.save(ignore_permissions=True)
	frappe.get_doc(stage.reference_doctype, stage.reference_name).add_comment(
		"Info", _("Approved electronically as {0} by {1}").format(row.column_label, frappe.utils.get_fullname(user)))
	_notify_turn(stage, [r for r in _waiting_on(stage) if r.name not in before])
	_maybe_auto_submit_source(stage)
	return _stage_summary(stage, user)


def _maybe_auto_submit_source(stage):
	"""Submit the source document itself once every signatory is genuinely Approved - sparing
	the approver a trip back to a now fully-signed draft just to click Submit.

	Deliberately does nothing if even one signatory was left Not Required: that's a conscious
	shortcut on this particular document, not full approval, so a human submits it themselves -
	see _sync_signatories()'s Not-Required default and the "Require" toggle on the Approvals page.
	"""
	if stage.docstatus != 0 or not stage.signatories:
		return
	if not all(row.status == "Approved" for row in stage.signatories):
		return
	doc = frappe.get_doc(stage.reference_doctype, stage.reference_name)
	if doc.docstatus != 0:
		return
	doc.flags.ignore_permissions = True
	savepoint = "before_is_approval_auto_submit"
	frappe.db.savepoint(savepoint)
	try:
		doc.submit()
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		frappe.log_error(title=f"Auto-submit after full approval failed: {stage.reference_doctype} {stage.reference_name}")


@frappe.whitelist()
def restart(stage_name):
	"""Clear every approval and rejection and re-render from the current document (keeps users and order)."""
	_require_manager()
	stage = _load_stage(stage_name, for_update=True)
	_require_open(stage)
	for row in stage.signatories:
		if row.status in ("Approved", "Rejected"):
			row.status, row.approved_on, row.sign_profile, row.pdf_sha256 = "Pending", None, None, None
			row.rejected_on, row.rejection_reason = None, None
	stage.source_changed = 0
	stage.save(ignore_permissions=True)
	frappe.get_doc(stage.reference_doctype, stage.reference_name).add_comment(
		"Info", _("Electronic approvals restarted by {0}").format(frappe.utils.get_fullname(frappe.session.user)))
	_enqueue_render(stage.name)
	return _stage_summary(stage, frappe.session.user)


@frappe.whitelist()
def download_pdf(stage_name):
	"""Serve the stage's current PDF to an IR Officer / HR Manager or an assigned signatory."""
	stage = frappe.get_doc(STAGE, stage_name)
	if not _can_view(stage):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	frappe.local.response.filename = f"{stage.reference_name} - {stage.name}.pdf".replace("/", "-")
	frappe.local.response.filecontent = _current_pdf_bytes(stage)
	frappe.local.response.type = "pdf"


# ---------- notifications ----------


def _describe(stage):
	who = f" - {stage.employee_name}" if stage.employee_name else ""
	return f"{_(stage.reference_doctype)} {stage.reference_name}{who}"


def _notify_turn(stage, rows):
	"""Tell each newly-due signatory it's their turn."""
	for row in rows:
		email = row.user and frappe.db.get_value("User", {"name": row.user, "enabled": 1}, "email")
		if not email:
			continue
		link = get_url(f"{PAGE_ROUTE}?stage={stage.name}")
		frappe.sendmail(
			recipients=[email],
			subject=_("Approval required: {0}").format(_describe(stage)),
			message=_("Your approval is required on <b>{0}</b> as <b>{1}</b>.<br><br><a href=\"{2}\">Open Approvals</a>")
			.format(escape_html(_describe(stage)), escape_html(row.column_label), link),
			reference_doctype=STAGE, reference_name=stage.name)


def _notify_rejected(stage, row, owner):
	"""Tell whoever created the document (if not the one rejecting) that it was rejected, and why."""
	if not owner or owner == frappe.session.user:
		return
	email = frappe.db.get_value("User", {"name": owner, "enabled": 1}, "email")
	if not email:
		return
	frappe.sendmail(
		recipients=[email],
		subject=_("Rejected: {0}").format(_describe(stage)),
		message=_("<b>{0}</b> was rejected by {1} (signing as {2}):<br><br><i>{3}</i><br><br>"
		          "Correct the document, then use <b>Restart Approvals</b> on <a href=\"{4}\">Approvals</a>.")
		.format(escape_html(_describe(stage)), escape_html(frappe.utils.get_fullname(frappe.session.user)),
		        escape_html(row.column_label), escape_html(row.rejection_reason),
		        get_url(f"{PAGE_ROUTE}?stage={stage.name}")),
		reference_doctype=STAGE, reference_name=stage.name)


def pending_by_user():
	"""{user: [(stage, signatory)]} for every approval that is due now (it's the user's turn)."""
	out = {}
	for name in frappe.get_all(STAGE, filters={"docstatus": 0, "status": "Open"}, pluck="name"):
		stage = frappe.get_doc(STAGE, name)
		if not stage.document:
			continue
		for row in _waiting_on(stage):
			if row.user:
				out.setdefault(row.user, []).append((stage, row))
	return out


def send_daily_reminders():
	"""Scheduler: one email per user listing the approvals waiting on them, with a link to the page."""
	link = get_url(PAGE_ROUTE)
	for user, items in pending_by_user().items():
		email = frappe.db.get_value("User", {"name": user, "enabled": 1}, "email")
		if not email:
			continue
		rows = "".join(
			"<tr>"
			f'<td style="padding:4px 8px;border:1px solid #ddd;">{escape_html(_(stage.reference_doctype))}</td>'
			f'<td style="padding:4px 8px;border:1px solid #ddd;"><a href="{get_url(f"{PAGE_ROUTE}?stage={stage.name}")}">'
			f"{escape_html(stage.reference_name)}</a></td>"
			f'<td style="padding:4px 8px;border:1px solid #ddd;">{escape_html(stage.employee_name or "")}</td>'
			f'<td style="padding:4px 8px;border:1px solid #ddd;">{escape_html(stage.branch or "")}</td>'
			f'<td style="padding:4px 8px;border:1px solid #ddd;">{escape_html(row.column_label)}</td>'
			f'<td style="padding:4px 8px;border:1px solid #ddd;">{format_date(stage.creation)}</td>'
			"</tr>"
			for stage, row in sorted(items, key=lambda i: i[0].creation))
		headers = "".join(f'<th style="padding:4px 8px;border:1px solid #ddd;text-align:left;">{_(h)}</th>'
		                  for h in ("Document Type", "Document", "Employee", "Branch", "Sign As", "Opened"))
		message = (
			f"<p>{_('The following documents are waiting for your approval:')}</p>"
			f'<table style="border-collapse:collapse;"><thead><tr>{headers}</tr></thead><tbody>{rows}</tbody></table>'
			f'<p><a href="{link}">{_("Open Approvals")}</a></p>')
		frappe.sendmail(recipients=[email], subject=_("{0} approval(s) waiting for you").format(len(items)),
		                message=message)
