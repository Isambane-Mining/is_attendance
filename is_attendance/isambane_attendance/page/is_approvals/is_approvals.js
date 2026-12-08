// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

/*
 * Approvals: IS Approval Stages (see is_attendance.controllers.approval_stage).
 *
 * IR Officer / HR Manager see every open stage and, per signatory slot, pick the user and the
 * Sign Order (same number = sign in parallel) or mark the slot Not Required. "Add Document"
 * starts electronic approval for one open document, even one from before the tracking start.
 * Everyone else sees only the stages where they're a signatory - outstanding ones, plus the
 * ones they've already signed with "Include Approved" - read-only apart from their own
 * "Review & Sign" (the PDF with Approve & Sign / Reject), enabled once it's their turn.
 */

const ISA_API = "is_attendance.controllers.approval_stage";
const ISA_DOCTYPES = [
	"Contract of Employment",
	"Status Change Form",
	"Termination Form",
	"Leave Application",
	"Job Requisition",
];
const ISA_STATUS_INDICATOR = {
	Pending: "orange",
	Approved: "green",
	Rejected: "red",
	"Not Required": "gray",
	Open: "orange",
	Completed: "blue",
	Cancelled: "red",
};

frappe.pages["is-approvals"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Approvals"), single_column: true });
	wrapper.isa = new ISApprovals(page);
};

frappe.pages["is-approvals"].on_page_show = function (wrapper) {
	const stage = frappe.utils.get_query_params().stage;
	if (wrapper.isa) wrapper.isa.refresh(stage);
};

class ISApprovals {
	constructor(page) {
		this.page = page;
		this.expanded = new Map(); // section key -> open, as the user last left it
		this.$body = $(`<div class="isa-page"></div>`).appendTo(page.main);
		this.add_style();
		this.doctype = page.add_field({
			fieldname: "reference_doctype",
			label: __("Document Type"),
			fieldtype: "Select",
			options: ["", ...ISA_DOCTYPES],
			change: () => this.refresh(),
		});
		this.search = page.add_field({
			fieldname: "search",
			label: __("Search"),
			fieldtype: "Data",
			placeholder: __("Document, employee, branch"),
			change: () => this.refresh(),
		});
		this.company = page.add_field({
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			change: () => this.refresh(),
		});
		this.branch = page.add_field({
			fieldname: "branch",
			label: __("Branch"),
			fieldtype: "Link",
			options: "Branch",
			change: () => this.refresh(),
		});
		this.employee = page.add_field({
			fieldname: "employee",
			label: __("Employee"),
			fieldtype: "Link",
			options: "Employee",
			change: () => this.refresh(),
		});
		this.include_approved = page.add_field({
			fieldname: "include_approved",
			label: __("Include Approved"),
			fieldtype: "Check",
			change: () => this.refresh(),
		});
		page.set_secondary_action(__("Refresh"), () => this.refresh(this.only_stage), "refresh");
	}

	refresh(stage) {
		this.only_stage = stage || null;
		frappe
			.call({
				method: `${ISA_API}.get_stages`,
				args: {
					include_approved: this.include_approved.get_value() ? 1 : 0,
					reference_doctype: this.doctype.get_value() || null,
					search: this.search.get_value() || null,
					company: this.company.get_value() || null,
					branch: this.branch.get_value() || null,
					employee: this.employee.get_value() || null,
					stage: this.only_stage,
				},
			})
			.then((r) => {
				const data = r.message || { stages: [] };
				this.is_manager = data.is_manager;
				this.setup_manager_menu();
				this.render(data.stages, data.total);
			});
	}

	setup_manager_menu() {
		if (!this.is_manager || this.menu_ready) return;
		this.menu_ready = true;
		this.page.set_primary_action(__("Add Document"), () => this.add_document(), "add");
		this.page.add_menu_item(__("Track Untracked Documents Now"), () =>
			frappe
				.call({ method: `${ISA_API}.create_missing_stages` })
				.then(() =>
					frappe.show_alert({
						message: __("Queued. Open documents without an Approval Stage will appear shortly."),
						indicator: "blue",
					})
				)
		);
	}

	add_document() {
		// Any open document without a stage, including ones created before the tracking start.
		const dialog = new frappe.ui.Dialog({
			title: __("Add Document to Electronic Approval"),
			fields: [
				{
					fieldname: "reference_doctype",
					label: __("Document Type"),
					fieldtype: "Select",
					options: ["", ...ISA_DOCTYPES],
					default: this.doctype.get_value() || "",
					reqd: 1,
					change: () => dialog.set_value("reference_name", ""),
				},
				{
					fieldname: "reference_name",
					label: __("Document"),
					fieldtype: "Dynamic Link",
					options: "reference_doctype",
					reqd: 1,
					description: __("Open documents that aren't in electronic approval yet."),
					get_query: () => ({
						query: `${ISA_API}.untracked_documents`,
						filters: { reference_doctype: dialog.get_value("reference_doctype") },
					}),
				},
			],
			primary_action_label: __("Add"),
			primary_action: (values) => {
				frappe
					.call({ method: `${ISA_API}.track_document`, args: values, freeze: true })
					.then((r) => {
						dialog.hide();
						const result = r.message || {};
						frappe.show_alert({
							message: result.existing
								? __("{0} is already in electronic approval.", [values.reference_name])
								: __("{0} added. Assign the signatories below.", [values.reference_name]),
							indicator: result.existing ? "blue" : "green",
						});
						if (result.stage) this.refresh(result.stage);
					});
			},
		});
		dialog.show();
	}

	render(stages, total) {
		this.last = { stages, total };
		this.$body.empty();
		const rows = stages.flatMap((s) => s.signatories);
		const $summary = $(`<div class="isa-summary"></div>`).appendTo(this.$body);
		this.stat($summary, __("Documents"), total ?? stages.length);
		this.stat($summary, __("Ready for me to sign"), rows.filter((r) => r.can_approve).length);
		if (this.is_manager) {
			this.stat(
				$summary,
				__("Unassigned signatories"),
				rows.filter((r) => r.status === "Pending" && !r.user).length
			);
		} else {
			this.stat(
				$summary,
				__("Mine, waiting on others"),
				rows.filter((r) => r.is_mine && r.status === "Pending" && !r.is_turn).length
			);
		}

		if (this.only_stage) {
			$(`<div class="isa-note">${__("Showing one document.")} <a>${__("Show all")}</a></div>`)
				.appendTo(this.$body)
				.find("a")
				.on("click", () => {
					frappe.set_route("is-approvals");
					this.refresh();
				});
		}
		if (!stages.length) {
			$(`<div class="isa-empty">${
				this.is_manager ? __("No open approvals.") : __("Nothing is waiting for your approval.")
			}</div>`).appendTo(this.$body);
			return;
		}
		if (total > stages.length) {
			$(`<div class="isa-note">${__("Showing the first {0} of {1} documents; narrow the filters to see the rest.", [
				stages.length,
				total,
			])}</div>`).appendTo(this.$body);
		}

		// Employee > Document Type > Document > signatories, each level collapsible. A level opens by
		// itself when it's the only one at its level (or one document is shown); explicit
		// expand/collapse choices are kept in this.expanded across refreshes.
		const employees = this.group(stages);
		const $tools = $(`<div class="isa-tools">
			<a data-action="expand">${__("Expand all")}</a> · <a data-action="collapse">${__("Collapse all")}</a>
		</div>`).appendTo(this.$body);
		$tools.find("a").on("click", (e) => this.set_all(employees, $(e.currentTarget).data("action") === "expand"));

		employees.forEach((emp) => {
			const $emp_body = this.collapsible(
				this.$body,
				emp.key,
				this.only_stage || employees.length === 1,
				this.employee_header(emp),
				"isa-employee"
			);
			emp.doctypes.forEach((group) => {
				const $group_body = this.collapsible(
					$emp_body,
					group.key,
					this.only_stage || emp.doctypes.length === 1,
					`<div class="isa-head-main"><span class="isa-doctype">${frappe.utils.escape_html(
						__(group.doctype)
					)}</span></div>${this.badges(group.stages)}`,
					"isa-doctype-group"
				);
				group.stages.forEach((stage) =>
					this.render_stage(stage, $group_body, this.only_stage || group.stages.length === 1)
				);
			});
		});
	}

	group(stages) {
		// The server orders by employee, then document type and age.
		const employees = [];
		const by_employee = {};
		stages.forEach((stage) => {
			const ek = stage.employee || "";
			let emp = by_employee[ek];
			if (!emp) {
				emp = by_employee[ek] = { key: `e:${ek}`, stage, stages: [], doctypes: [], by_doctype: {} };
				employees.push(emp);
			}
			emp.stages.push(stage);
			let group = emp.by_doctype[stage.reference_doctype];
			if (!group) {
				group = emp.by_doctype[stage.reference_doctype] = {
					key: `d:${ek}:${stage.reference_doctype}`,
					doctype: stage.reference_doctype,
					stages: [],
				};
				emp.doctypes.push(group);
			}
			group.stages.push(stage);
		});
		return employees;
	}

	employee_header(emp) {
		const esc = frappe.utils.escape_html;
		const distinct = (field) => [...new Set(emp.stages.map((s) => s[field]).filter(Boolean))];
		const details = [
			distinct("branch").map(esc).join(", "),
			distinct("designation").map(esc).join(", "),
		].filter(Boolean);
		const name = emp.stage.employee
			? `${esc(emp.stage.employee_name || emp.stage.employee)} <span class="text-muted isa-employee-id">(${esc(
					emp.stage.employee
			  )})</span>`
			: __("No employee");
		return `<div class="isa-head-main">
				<div class="isa-employee-name">${name}</div>
				${details.length ? `<div class="text-muted small">${details.join(" · ")}</div>` : ""}
			</div>${this.badges(emp.stages, emp.doctypes.length)}`;
	}

	badges(stages, doctype_count) {
		const rows = stages.flatMap((s) => s.signatories);
		const ready = rows.filter((r) => r.can_approve).length;
		const unassigned = rows.filter((r) => r.status === "Pending" && !r.user).length;
		const parts = [];
		if (doctype_count > 1) parts.push(`<span class="isa-badge">${__("{0} types", [doctype_count])}</span>`);
		parts.push(
			`<span class="isa-badge">${
				stages.length === 1 ? __("1 document") : __("{0} documents", [stages.length])
			}</span>`
		);
		if (ready) parts.push(`<span class="isa-badge isa-badge-blue">${__("{0} ready for me", [ready])}</span>`);
		if (this.is_manager && unassigned)
			parts.push(`<span class="isa-badge isa-badge-orange">${__("{0} unassigned", [unassigned])}</span>`);
		return `<div class="isa-badges">${parts.join("")}</div>`;
	}

	is_open(key, fallback) {
		return this.expanded.has(key) ? this.expanded.get(key) : !!fallback;
	}

	set_all(employees, open) {
		employees.forEach((emp) => {
			this.expanded.set(emp.key, open);
			emp.doctypes.forEach((group) => {
				this.expanded.set(group.key, open);
				group.stages.forEach((stage) => this.expanded.set(`s:${stage.name}`, open));
			});
		});
		this.render(this.last.stages, this.last.total);
	}

	collapsible($parent, key, open_default, header_html, cls, render_body) {
		// render_body (optional) builds the body on first open, so long lists stay light.
		const $wrap = $(`<div class="isa-section ${cls}"></div>`).appendTo($parent);
		const $head = $(`<div class="isa-section-head">
				<span class="isa-chevron">${frappe.utils.icon("down", "sm")}</span>${header_html}
			</div>`).appendTo($wrap);
		const $body = $(`<div class="isa-section-body"></div>`).appendTo($wrap);
		let built = !render_body;
		const show = (open) => {
			$wrap.toggleClass("isa-collapsed", !open);
			if (open && !built) {
				built = true;
				render_body($body);
			}
		};
		show(this.is_open(key, open_default));
		$head.on("click", (e) => {
			if ($(e.target).closest("a, button, input, select").length) return;
			const open = $wrap.hasClass("isa-collapsed");
			this.expanded.set(key, open);
			show(open);
		});
		return $body;
	}

	stat($parent, label, value) {
		$(
			`<div class="isa-stat"><div class="isa-stat-value">${value}</div><div class="isa-stat-label">${label}</div></div>`
		).appendTo($parent);
	}

	render_stage(stage, $parent, open_default) {
		const esc = frappe.utils.escape_html;
		const route = `/desk/${frappe.router.slug(stage.reference_doctype)}/${encodeURIComponent(stage.reference_name)}`;
		const waiting = stage.waiting_on.length
			? `${__("Waiting on")}: ${stage.waiting_on
					.map((w) => `<b>${esc(w.label)}</b>${w.user ? ` (${esc(w.user)})` : ` (${__("unassigned")})`}`)
					.join(", ")}`
			: "";
		const ready = stage.signatories.filter((r) => r.can_approve).length;
		const header = `
			<div class="isa-head-main">
				<div class="isa-title"><a href="${route}">${esc(stage.reference_name)}</a></div>
				<div class="text-muted small">
					${stage.company ? esc(stage.company) + " · " : ""}${__("opened")} ${frappe.datetime.comment_when(stage.creation)}
				</div>
				${
					stage.status === "Rejected"
						? `<div class="small isa-rejected">${stage.rejected_by
								.map((r) => `${__("Rejected by")} <b>${esc(r.label)}</b> (${esc(r.user || "")}): ${esc(r.reason || "")}`)
								.join("<br>")}</div>`
						: waiting && stage.docstatus === 0
						? `<div class="small isa-waiting">${waiting}</div>`
						: ""
				}
			</div>
			<div class="isa-head-right">
				${ready ? `<span class="isa-badge isa-badge-blue">${__("Ready for me")}</span>` : ""}
				<span class="indicator-pill ${ISA_STATUS_INDICATOR[stage.status] || "gray"}">${__(stage.status)}</span>
				<span class="isa-progress">${stage.approved_count} / ${stage.required_count}</span>
			</div>`;
		this.collapsible($parent, `s:${stage.name}`, open_default, header, "isa-card frappe-card", ($body) =>
			this.render_stage_body(stage, $body)
		);
	}

	render_stage_body(stage, $body) {
		const esc = frappe.utils.escape_html;
		$body.html(`
				${
					stage.status === "Rejected"
						? `<div class="isa-warning">${__(
								"Signing is stopped. Correct the document, then click Restart Approvals to send it round again."
						  )}</div>`
						: ""
				}
				${
					stage.source_changed
						? `<div class="isa-warning">${__(
								"The document was changed after the first approval. The PDF shows the version that was approved."
						  )}</div>`
						: ""
				}
				<div class="isa-actions"></div>
				<div class="table-responsive">
				<table class="table table-sm isa-table">
					<thead><tr>
						<th class="isa-order">${__("Order")}</th>
						<th>${__("Signatory")}</th>
						<th>${__("Assigned User")}</th>
						<th>${__("Status")}</th>
						<th>${__("Approved On")}</th>
						<th></th>
					</tr></thead>
					<tbody></tbody>
				</table>
				</div>`);

		const $actions = $body.find(".isa-actions");
		if (stage.has_pdf) {
			$(`<button class="btn btn-xs btn-default">${__("View PDF")}</button>`)
				.appendTo($actions)
				.on("click", () =>
					window.open(
						`/api/method/${ISA_API}.download_pdf?stage_name=${encodeURIComponent(stage.name)}`,
						"_blank"
					)
				);
		} else {
			$(`<span class="text-muted small">${__("PDF is being generated…")}</span>`).appendTo($actions);
		}
		if (stage.can_restart && (stage.approved_count || stage.status === "Rejected")) {
			$(`<button class="btn btn-xs btn-default">${__("Restart Approvals")}</button>`)
				.appendTo($actions)
				.on("click", () =>
					frappe.confirm(
						__("Clear every approval on {0} and regenerate the PDF from the current document?", [
							stage.reference_name,
						]),
						() => this.call("restart", { stage_name: stage.name })
					)
				);
		}

		const $tbody = $body.find("tbody");
		let group = null;
		stage.signatories.forEach((row) => {
			if (row.group_heading && row.group_heading !== group) {
				$(`<tr class="isa-group"><td colspan="6">${esc(row.group_heading)}</td></tr>`).appendTo($tbody);
			}
			group = row.group_heading;
			this.render_row($tbody, stage, row);
		});
	}

	render_row($tbody, stage, row) {
		const esc = frappe.utils.escape_html;
		const status_html = `<span class="indicator-pill ${ISA_STATUS_INDICATOR[row.status] || "gray"}">${__(
			row.status
		)}</span>${row.is_turn ? ` <span class="isa-turn">${__("due now")}</span>` : ""}`;
		const $tr = $(`
			<tr class="${row.is_mine ? "isa-mine" : ""}">
				<td class="isa-order"></td>
				<td>${esc(row.column_label)}</td>
				<td class="isa-user"></td>
				<td>${status_html}${
				row.status === "Rejected" && row.rejection_reason
					? `<div class="small text-muted isa-reason">${esc(row.rejection_reason)}</div>`
					: ""
			}</td>
				<td>${row.approved_on ? frappe.datetime.str_to_user(row.approved_on) : ""}</td>
				<td class="isa-row-actions text-right"></td>
			</tr>`).appendTo($tbody);

		const $order = $tr.find(".isa-order");
		const $user = $tr.find(".isa-user");
		if (row.can_assign) {
			$(`<input type="number" min="1" class="form-control input-xs isa-order-input" value="${row.sign_order}">`)
				.appendTo($order)
				.on("change", (e) => {
					const value = parseInt(e.target.value, 10);
					if (!value || value < 1 || value === row.sign_order) return;
					this.call("set_sign_order", { stage_name: stage.name, row_name: row.name, sign_order: value });
				});
		} else {
			$order.text(row.sign_order);
		}

		if (row.can_assign && row.status === "Pending") {
			const control = frappe.ui.form.make_control({
				parent: $user,
				df: {
					fieldtype: "Link",
					options: "User",
					fieldname: `user_${row.name}`,
					placeholder: __("Assign user"),
					get_query: () => ({ filters: { enabled: 1, user_type: "System User" } }),
					change: () => {
						const value = control.get_value() || null;
						if (value === (row.user || null)) return;
						row.user = value;
						this.call("assign", { stage_name: stage.name, row_name: row.name, user: value });
					},
				},
				only_input: true,
				render_input: true,
			});
			control.set_value(row.user || "");
		} else {
			$user.text(row.full_name || row.user || "");
		}

		const $act = $tr.find(".isa-row-actions");
		if (row.can_approve) {
			$(`<button class="btn btn-xs btn-primary">${__("Review & Sign")}</button>`)
				.appendTo($act)
				.on("click", () => this.review(stage, row));
		} else if (row.is_mine && row.status === "Pending" && !row.is_turn) {
			$(`<span class="text-muted small">${__("Not your turn yet")}</span>`).appendTo($act);
		}
		if (row.can_assign) {
			const not_required = row.status === "Not Required";
			$(`<button class="btn btn-xs btn-default">${not_required ? __("Require") : __("Not Required")}</button>`)
				.appendTo($act)
				.on("click", () =>
					this.call("set_not_required", {
						stage_name: stage.name,
						row_name: row.name,
						not_required: not_required ? 0 : 1,
					})
				);
		}
	}

	review(stage, row) {
		// The PDF as it stands, with Approve & Sign / Reject underneath.
		const esc = frappe.utils.escape_html;
		const url = `/api/method/${ISA_API}.download_pdf?stage_name=${encodeURIComponent(stage.name)}&_=${Date.now()}`;
		const dialog = new frappe.ui.Dialog({
			title: __("{0}: {1}", [__(stage.reference_doctype), stage.reference_name]),
			size: "extra-large",
			fields: [
				{
					fieldname: "pdf",
					fieldtype: "HTML",
					options: `<div class="isa-review-note">${__(
						"Signing as <b>{0}</b>. Approving adds your saved signature, name and today's date to this PDF.",
						[esc(row.column_label)]
					)} <a href="${url}" target="_blank">${__("Open in new tab")}</a></div>
					<iframe class="isa-review-pdf" src="${url}"></iframe>`,
				},
			],
			primary_action_label: __("Approve & Sign"),
			primary_action: () => {
				dialog.hide();
				this.call("approve", { stage_name: stage.name, row_name: row.name }, __("Signed"));
			},
			secondary_action_label: __("Reject"),
			secondary_action: () => {
				dialog.hide();
				frappe.prompt(
					{
						fieldname: "reason",
						fieldtype: "Small Text",
						label: __("Reason"),
						reqd: 1,
						description: __(
							"Signing stops for everyone until HR corrects the document and restarts approvals. The reason is added to the document's timeline."
						),
					},
					(values) =>
						this.call(
							"reject",
							{ stage_name: stage.name, row_name: row.name, reason: values.reason },
							__("Rejected")
						),
					__("Reject {0}", [stage.reference_name]),
					__("Reject")
				);
			},
		});
		dialog.get_secondary_btn().removeClass("btn-default btn-secondary").addClass("btn-danger");
		dialog.show();
	}

	call(method, args, success) {
		frappe.call({ method: `${ISA_API}.${method}`, args, freeze: true }).then(() => {
			if (success) frappe.show_alert({ message: success, indicator: "green" });
			this.refresh(this.only_stage);
		});
	}

	add_style() {
		if (document.getElementById("isa-style")) return;
		$(`<style id="isa-style">
			.isa-summary { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
			.isa-stat { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-md);
				padding: 10px 16px; min-width: 140px; }
			.isa-stat-value { font-size: var(--text-2xl); font-weight: 600; }
			.isa-stat-label { color: var(--text-muted); font-size: var(--text-sm); }
			.isa-tools { margin: 4px 0 8px; font-size: var(--text-sm); color: var(--text-muted); text-align: right; }
			.isa-tools a { cursor: pointer; }
			.isa-section-head { display: flex; align-items: center; gap: 10px; cursor: pointer; user-select: none; }
			.isa-head-main { flex: 1; min-width: 0; }
			.isa-chevron { display: inline-flex; transition: transform .15s; color: var(--text-muted); }
			.isa-collapsed > .isa-section-head .isa-chevron { transform: rotate(-90deg); }
			.isa-collapsed > .isa-section-body { display: none; }
			.isa-employee { border: 1px solid var(--border-color); border-radius: var(--border-radius-md);
				background: var(--card-bg); margin-bottom: 8px; }
			.isa-employee > .isa-section-head { padding: 10px 14px; }
			.isa-employee > .isa-section-body { padding: 0 14px 6px 38px; }
			.isa-employee-name { font-weight: 600; font-size: var(--text-md); }
			.isa-employee-id { font-weight: 400; }
			.isa-doctype-group { border-top: 1px solid var(--border-color); }
			.isa-doctype-group > .isa-section-head { padding: 8px 0; }
			.isa-doctype-group > .isa-section-body { padding: 0 0 8px 24px; }
			.isa-doctype { font-weight: 600; }
			.isa-badges, .isa-head-right { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
			.isa-badge { font-size: var(--text-xs); padding: 2px 8px; border-radius: 10px; background: var(--subtle-fg);
				color: var(--text-muted); white-space: nowrap; }
			.isa-badge-blue { background: var(--bg-blue); color: var(--text-on-blue); }
			.isa-badge-orange { background: var(--bg-orange); color: var(--text-on-orange); }
			.isa-card { padding: 10px 14px; margin-bottom: 8px; box-shadow: none; border: 1px solid var(--border-color); }
			.isa-card > .isa-section-body { padding-top: 4px; }
			.isa-title { font-weight: 600; font-size: var(--text-base); word-break: break-word; }
			.isa-waiting { margin-top: 4px; }
			.isa-progress { font-weight: 600; color: var(--text-muted); }
			.isa-actions { display: flex; gap: 8px; margin: 10px 0 6px; align-items: center; }
			.isa-table { margin-bottom: 0; }
			.isa-table td { vertical-align: middle; }
			.isa-order { width: 70px; }
			.isa-order-input { width: 56px; }
			.isa-user { min-width: 220px; }
			.isa-group td { font-weight: 600; background: var(--subtle-fg); }
			.isa-mine td { background: var(--bg-blue); }
			.isa-turn { font-size: var(--text-xs); color: var(--text-muted); }
			.isa-warning { margin-top: 8px; padding: 6px 10px; border-radius: var(--border-radius); background: var(--bg-orange);
				color: var(--text-on-orange); font-size: var(--text-sm); }
			.isa-rejected { margin-top: 4px; color: var(--red-600); }
			.isa-reason { white-space: pre-wrap; max-width: 260px; }
			.isa-review-note { margin-bottom: 8px; color: var(--text-muted); }
			.isa-review-pdf { width: 100%; height: 72vh; border: 1px solid var(--border-color); border-radius: var(--border-radius); }
			.isa-empty, .isa-note { color: var(--text-muted); padding: 12px 0; }
			.isa-note a { cursor: pointer; }
		</style>`).appendTo("head");
	}
}
