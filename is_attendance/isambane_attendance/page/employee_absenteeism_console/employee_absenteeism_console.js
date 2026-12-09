/* global is_attendance */
frappe.provide("is_attendance");
frappe.pages["employee-absenteeism-console"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Employee Absenteeism"),
		single_column: true,
	});
	wrapper.absenteeism = new is_attendance.EmployeeAbsenteeism(page);
};
frappe.pages["employee-absenteeism-console"].on_page_show = function (wrapper) {
	const name = frappe.get_route()[1];
	if (name && wrapper.absenteeism) wrapper.absenteeism.ready.then(() => wrapper.absenteeism.open(name));
};
is_attendance.EmployeeAbsenteeism = class {
	constructor(page) {
		this.page = page;
		this.rows = [];
		this.controls = {};
		this.filters = {};
		this.dirty = false;
		this.api = "is_attendance.controllers.absenteeism.";
		this.ready = this.setup();
	}
	async call(method, args = {}) {
		return (await frappe.call({ method: this.api + method, args })).message;
	}
	async setup() {
		this.permissions = await this.call("capabilities");
		await frappe.require([
			"/assets/is_attendance/js/employee_absenteeism_identity.js",
			"/assets/is_attendance/js/employee_absenteeism_report.js",
		]);
		this.root = $(`<div class="ea-module">
            <div class="ea-tabs" role="tablist">
                <button class="btn ea-tab active" role="tab" aria-selected="true" data-tab="capture">${__(
					"Capture"
				)}</button>
                <button class="btn ea-tab" role="tab" aria-selected="false" data-tab="report">${__(
					"Report"
				)}</button>
            </div>
            <section class="ea-capture" role="tabpanel">
                <div class="ea-open"><div class="ea-existing"></div>
                    <button class="btn btn-default ea-load">${__("Open Submission")}</button>
                    <button class="btn btn-default ea-new">${__("New")}</button>
                </div>
                <div class="ea-status text-muted" aria-live="polite"></div>
                <h4 class="ea-section">${__("Submission Details")}</h4><div class="ea-fields"></div>
                <div class="ea-duplicate"></div>
                <h4 class="ea-section">${__("Personnel")}</h4><div class="ea-personnel"></div>
                <h4 class="ea-heading">${__("Absent Employees")}</h4>
                <div class="ea-scroll"><table class="ea-employees"><thead><tr>
                    <th>#</th><th>${__("Employee Number")} *</th><th>${__("Employee Name")}</th>
                    <th>${__("Absence Type")} *</th><th>${__("Remarks")}</th><th></th>
                </tr></thead><tbody></tbody></table></div>
                <button class="btn btn-default ea-add">+ ${__("Add Employee")}</button>
                <div class="ea-actions"><strong class="ea-total" aria-live="polite"></strong>
                    <button class="btn btn-primary ea-save">${__("Save Absences")}</button></div>
            </section>
            <section class="ea-report" role="tabpanel" hidden>
                <div class="ea-filters"></div><button class="btn btn-primary ea-generate">${__(
					"Generate Report"
				)}</button>
                <div class="ea-results" aria-live="polite"><p class="text-muted">${__(
					"Choose filters and generate a report to preview it here."
				)}</p></div>
            </section>
        </div>`).appendTo(this.page.main);
		this.root.data("absenteeism", this);
		this.root.prepend(`<style>
		.ea-module{padding:20px;background:var(--card-bg);border:1px solid var(--border-color);border-radius:10px;margin:12px 0}.ea-tabs{border-bottom:1px solid var(--border-color);display:flex;gap:10px;margin-bottom:22px}.ea-tab{padding:12px 22px;border-radius:6px 6px 0 0}.ea-tab.active{color:var(--primary);background:var(--control-bg);border-bottom:3px solid var(--primary);font-weight:600}.ea-fields,.ea-filters{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px 20px}.ea-filters{grid-template-columns:repeat(4,minmax(0,1fr))}.ea-open{display:flex;align-items:center;gap:10px}.ea-existing{max-width:420px;flex:1}.ea-existing .form-group{margin-bottom:8px}.ea-status{margin:5px 0 15px}.ea-heading{padding:12px;background:#deedf5;color:#142d40;margin:20px 0 0}.ea-employees{width:100%;border-collapse:collapse;min-width:1020px;table-layout:fixed}.ea-employees th,.ea-employees td{padding:9px;border:1px solid var(--border-color);vertical-align:top}.ea-employees th{background:var(--control-bg)}.ea-employees th:nth-child(1){width:36px}.ea-employees th:nth-child(2){width:19%}.ea-employees th:nth-child(3){width:29%}.ea-employees th:nth-child(4){width:23%}.ea-employees th:last-child{width:40px}.ea-employees .control-value{white-space:normal;overflow-wrap:anywhere;min-height:36px}.ea-employees .clearfix{display:none}.ea-employees .form-group{margin-bottom:0}.ea-employees textarea{min-height:36px!important;height:36px!important;max-height:120px}.ea-scroll{overflow:visible;position:relative;margin-bottom:12px}.ea-actions{display:flex;justify-content:space-between;align-items:center;margin-top:20px}.ea-personnel{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:4px 20px}.ea-section{font-size:14px;margin:16px 0 12px;font-weight:600}.ea-identity-state{display:block;color:var(--text-muted);font-size:12px}.ea-personnel .control-value{white-space:normal;overflow-wrap:anywhere}.ea-personnel .control-value,.ea-employees .control-value{color:var(--text-color)}.ea-results{margin-top:24px}.ea-sheet{margin:18px 0 30px}.ea-sheet canvas{width:100%;height:auto;display:block;border:1px solid #81909c}.ea-sheet-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:12px}.ea-duplicate{margin:8px 0}.ea-duplicate:empty{display:none}@media(max-width:700px){.ea-module{padding:12px}.ea-fields,.ea-filters,.ea-personnel{grid-template-columns:1fr}.ea-open{flex-wrap:wrap}.ea-sheet-actions{flex-wrap:wrap}}
		</style>`);
		this.root.find(".ea-tab").on("click", (e) => this.tab(e.currentTarget.dataset.tab));
		this.existing = this.control(this.root.find(".ea-existing"), {
			fieldname: "existing",
			label: __("Saved Submission"),
			fieldtype: "Link",
			options: "Employee Absenteeism",
			description: __("Reference · Site · Date · Shift"),
			get_query: () => ({ query: this.api + "submission_query" }),
		});
		const employeeQuery = () => ({ query: this.api + "employee_query" });
		const definitions = [
			{
				fieldname: "site",
				label: __("Site"),
				fieldtype: "Link",
				options: "Branch",
				get_query: () => ({ query: this.api + "site_query" }),
			},
			{ fieldname: "date", label: __("Date"), fieldtype: "Date", default: frappe.datetime.get_today() },
			{ fieldname: "shift", label: __("Shift"), fieldtype: "Select", options: "\nDay\nNight" },
			{
				fieldname: "supervisor",
				label: __("Supervisor Employee ID"),
				fieldtype: "Link",
				options: "Employee",
				get_query: employeeQuery,
			},
			{
				fieldname: "controller",
				label: __("Controller Employee ID"),
				fieldtype: "Link",
				options: "Employee",
				get_query: employeeQuery,
			},
		];
		definitions.splice(4, 0, {
			fieldname: "supervisor_name",
			label: __("Supervisor Full Name"),
			fieldtype: "Data",
			read_only: 1,
			identity_name: true,
		});
		definitions.push({
			fieldname: "controller_name",
			label: __("Controller Full Name"),
			fieldtype: "Data",
			read_only: 1,
			identity_name: true,
		});
		definitions.forEach((df) => {
			df.reqd = df.identity_name ? 0 : 1;
			if (!df.identity_name)
				df.change = () => {
					this.changed();
					if (["site", "date", "shift"].includes(df.fieldname)) this.checkExisting();
					return this.personnelBindings?.[df.fieldname]?.refresh();
				};
			const target = ["site", "date", "shift"].includes(df.fieldname) ? ".ea-fields" : ".ea-personnel";
			this.controls[df.fieldname] = this.control($("<div>").appendTo(this.root.find(target)), df);
		});
		this.personnelBindings = {};
		for (const field of ["supervisor", "controller"]) {
			this.personnelBindings[field] = is_attendance.bind_absenteeism_identity({
				get_employee: () => this.controls[field].value || "",
				is_active: () => !this.loading && this.permissions.can_capture,
				set_identity: (identity) => {
					const name = this.controls[field + "_name"];
					name.set_input(identity.employee_name || "");
					name.df.description = this.identityStatus(identity.status);
					name.set_description();
				},
			});
		}
		[
			{
				fieldname: "site",
				label: __("Site"),
				fieldtype: "Link",
				options: "Branch",
				get_query: () => ({ query: this.api + "site_query" }),
			},
			{
				fieldname: "from_date",
				label: __("From Date"),
				fieldtype: "Date",
				default: frappe.datetime.get_today(),
				reqd: 1,
			},
			{
				fieldname: "to_date",
				label: __("To Date"),
				fieldtype: "Date",
				default: frappe.datetime.get_today(),
				reqd: 1,
			},
			{ fieldname: "shift", label: __("Shift"), fieldtype: "Select", options: "All\nDay\nNight" },
		].forEach((df) => {
			this.filters[df.fieldname] = this.control($("<div>").appendTo(this.root.find(".ea-filters")), df);
		});
		this.root.find(".ea-add").on("click", () => {
			this.addRow();
			this.changed();
		});
		this.root.find(".ea-save").on("click", () => this.save());
		this.root.find(".ea-new").on("click", () => this.discard(() => this.reset()));
		this.root.find(".ea-load").on("click", () => {
			const name = this.existing.get_value();
			if (name) this.open(name);
		});
		this.root.find(".ea-generate").on("click", () => this.generate());
		await this.reset();
		if (!this.permissions.can_capture) this.tab("report");
	}
	control(parent, df, onlyInput = false) {
		const control = frappe.ui.form.make_control({
			parent,
			df: { ...df, only_select: true },
			only_input: onlyInput,
			render_input: true,
		});
		if (df.default) control.set_value(df.default);
		return control;
	}
	tab(name) {
		this.root.find(".ea-tab").each((i, el) => {
			const selected = el.dataset.tab === name;
			$(el).toggleClass("active", selected).attr("aria-selected", String(selected));
		});
		this.root.find(".ea-capture").prop("hidden", name !== "capture");
		this.root.find(".ea-report").prop("hidden", name !== "report");
	}
	changed() {
		if (!this.loading) {
			this.dirty = true;
			this.root.find(".ea-status").text(__("Unsaved changes"));
		}
	}
	discard(action) {
		if (this.dirty) frappe.confirm(__("Discard unsaved changes?"), action);
		else return action();
	}
	async reset() {
		if (this.saving) return;
		const generation = (this.loadGeneration = (this.loadGeneration || 0) + 1);
		this.loading = true;
		this.cancelIdentityLookups();
		this.doc = null;
		await Promise.all(
			Object.entries(this.controls).map(([key, c]) =>
				c.set_value(key === "date" ? frappe.datetime.get_today() : "")
			)
		);
		if (generation !== this.loadGeneration) return;
		this.rows = [];
		this.root.find("tbody").empty();
		this.addRow();
		await this.rows[0].ready;
		if (generation !== this.loadGeneration) return;
		this.existing.set_value("");
		this.root.find(".ea-duplicate").empty();
		this.loading = false;
		this.dirty = false;
		this.root.find(".ea-status").text(__("New submission"));
		this.setEditable(this.permissions.can_capture);
	}
	setEditable(editable) {
		Object.values(this.controls).forEach((c) => {
			c.df.read_only = Boolean(c.df.identity_name) || !editable;
			c.refresh();
		});
		this.rows.forEach((row) =>
			Object.values(row.controls).forEach((c) => {
				c.df.read_only = Boolean(c.df.identity_name) || !editable;
				c.refresh();
			})
		);
		this.root.find(".ea-save,.ea-add,.ea-remove").prop("disabled", !editable);
	}
	identityStatus(status) {
		if (!status || status === "Active") return "";
		if (status === "Loading") return __("Retrieving name…");
		if (status === "Missing") return __("Employee not found");
		if (status === "Unavailable") return __("Unable to retrieve name");
		return __("Employee status: {0}", [status]);
	}
	cancelIdentityLookups() {
		Object.values(this.personnelBindings || {}).forEach((binding) => binding.invalidate());
		this.rows.forEach((row) => row.identity?.invalidate());
	}
	addRow(values = {}) {
		const row = { controls: {} };
		row.el = $(
			'<tr><td class="ea-index"></td><td></td><td></td><td></td><td></td><td><button class="btn btn-xs btn-default ea-remove" aria-label="Remove employee">×</button></td></tr>'
		).appendTo(this.root.find("tbody"));
		[
			{
				fieldname: "employee",
				fieldtype: "Link",
				options: "Employee",
				reqd: 1,
				get_query: () => ({ query: this.api + "employee_query" }),
			},
			{ fieldname: "employee_name", fieldtype: "Data", read_only: 1, identity_name: true },
			{
				fieldname: "absence_type",
				fieldtype: "Select",
				reqd: 1,
				options:
					"\nSick Leave\nAnnual Leave\nAbsent Without Notice\nFamily Responsibility Leave\nOther",
			},
			{ fieldname: "remarks", fieldtype: "Small Text" },
		].forEach((df, i) => {
			if (!df.identity_name)
				df.change = () => {
					if (df.fieldname === "employee") {
						const value = row.controls.employee.value;
						if (
							value &&
							this.rows.some(
								(other) => other !== row && other.controls.employee.value === value
							)
						) {
							frappe.msgprint(__("This employee is already in the submission."));
							row.controls.employee.set_input("");
						}
					}
					this.changed();
					this.numberRows();
					if (df.fieldname === "employee") return row.identity?.refresh();
				};
			row.controls[df.fieldname] = this.control(row.el.children().eq(i + 1), df, !df.identity_name);
			// Saved data comes from the document/branch-checked load API, including for readers.
			if (values[df.fieldname]) row.controls[df.fieldname].set_input(values[df.fieldname]);
		});
		row.status = $('<small class="ea-identity-state" aria-live="polite">').appendTo(
			row.el.children().eq(2)
		);
		row.identity = is_attendance.bind_absenteeism_identity({
			get_employee: () => row.controls.employee.value || "",
			is_active: () => this.rows.includes(row) && this.permissions.can_capture,
			set_identity: (identity) => {
				row.controls.employee_name.set_input(identity.employee_name || "");
				row.status.text(this.identityStatus(identity.status));
			},
		});
		row.el.find(".ea-remove").on("click", () => {
			row.identity.invalidate();
			row.el.remove();
			this.rows = this.rows.filter((other) => other !== row);
			this.numberRows();
			this.changed();
		});
		row.ready = Promise.resolve();
		this.rows.push(row);
		this.numberRows();
	}
	numberRows() {
		this.rows.forEach((row, i) => row.el.find(".ea-index").text(i + 1));
		const count = new Set(this.rows.map((row) => row.controls.employee.value).filter(Boolean)).size;
		this.root.find(".ea-total").text(__("Total Absent: {0}", [count]));
	}
	values(controls) {
		return Object.fromEntries(
			Object.entries(controls).map(([key, control]) => [key, control.get_value()])
		);
	}
	async checkExisting() {
		if (this.loading) return;
		const args = this.values(this.controls),
			token = JSON.stringify([args.site, args.date, args.shift]);
		this.lookupToken = token;
		this.root.find(".ea-duplicate").empty();
		if (!args.site || !args.date || !args.shift) return;
		const name = await this.call("find_submission", {
			site: args.site,
			date: args.date,
			shift: args.shift,
		});
		if (token !== this.lookupToken || !name || name === this.doc?.name) return;
		const box = this.root
			.find(".ea-duplicate")
			.text(__("A submission already exists for this site, date and shift. "));
		$('<button class="btn btn-default btn-xs">')
			.text(__("Open Existing Submission"))
			.appendTo(box)
			.on("click", () => this.open(name));
	}
	open(name) {
		if (this.saving) return;
		return this.discard(async () => {
			const generation = (this.loadGeneration = (this.loadGeneration || 0) + 1);
			this.loading = true;
			this.cancelIdentityLookups();
			this.setEditable(false);
			try {
				const doc = await this.call("load_submission", { name });
				if (generation !== this.loadGeneration) return;
				this.doc = doc;
				for (const field of ["supervisor_name", "controller_name"]) {
					this.controls[field].df.description = "";
					this.controls[field].set_description();
				}
				frappe.utils.add_link_title("Employee", doc.supervisor, doc.supervisor_name);
				frappe.utils.add_link_title("Employee", doc.controller, doc.controller_name);
				// Hydrate the authorised saved document; do not run capture-only Employee searches for readers.
				Object.entries(this.controls).forEach(([key, c]) => c.set_input(doc[key]));
				this.rows = [];
				this.root.find("tbody").empty();
				doc.absent_employees.forEach((row) => this.addRow(row));
				await Promise.all(this.rows.map((row) => row.ready));
				if (generation !== this.loadGeneration) return;
				this.dirty = false;
				this.existing.set_value(name);
				this.root.find(".ea-duplicate").empty();
				this.root
					.find(".ea-status")
					.text(
						`${name} · ${doc.site} · ${frappe.datetime.str_to_user(doc.date)} · ${doc.shift} · ${
							doc.total_absent
						} ${__("absent employees")}`
					);
				this.tab("capture");
			} catch (error) {
				if (generation === this.loadGeneration)
					this.root.find(".ea-status").text(__("Unable to open submission"));
			} finally {
				if (generation === this.loadGeneration) {
					this.loading = false;
					this.setEditable(this.doc ? this.permissions.can_write : this.permissions.can_capture);
				}
			}
		});
	}
	async save() {
		if (this.saving || this.loading) return;
		const data = this.values(this.controls);
		data.absent_employees = this.rows.map((row) => this.values(row.controls));
		for (const [key, control] of Object.entries(this.controls))
			if (control.df.reqd && !data[key]) {
				frappe.msgprint(__("{0} is required.", [control.df.label]));
				return;
			}
		if (
			!data.absent_employees.length ||
			data.absent_employees.some((row) => !row.employee || !row.absence_type)
		) {
			frappe.msgprint(__("Add employees and select an Absence Type for every row."));
			return;
		}
		if (new Set(data.absent_employees.map((r) => r.employee)).size !== data.absent_employees.length) {
			frappe.msgprint(__("Duplicate employees are not allowed."));
			return;
		}
		if (this.doc) Object.assign(data, { name: this.doc.name, modified: this.doc.modified });
		this.saving = true;
		const inputs = this.root.find(
			".ea-capture input,.ea-capture select,.ea-capture textarea,.ea-capture button"
		);
		const disabledBefore = inputs.toArray().map((input) => input.disabled);
		inputs.prop("disabled", true);
		try {
			this.doc = await this.call("save_submission", { data });
			this.dirty = false;
			this.existing.set_value(this.doc.name);
			this.root
				.find(".ea-status")
				.text(
					`${this.doc.name} · ${__("Saved")} · ${this.doc.total_absent} ${__("absent employees")}`
				);
			this.root.find(".ea-duplicate").empty();
			frappe.show_alert({ message: __("Absences saved"), indicator: "green" });
		} finally {
			inputs.each((i, input) => {
				input.disabled = disabledBefore[i];
			});
			this.saving = false;
		}
	}
	async generate() {
		const args = this.values(this.filters),
			button = this.root.find(".ea-generate").prop("disabled", true);
		const results = this.root.find(".ea-results").empty();
		try {
			if (!args.from_date || !args.to_date) {
				frappe.msgprint(__("From Date and To Date are required."));
				return;
			}
			const data = await this.call("generate_report", args);
			if (!data.reports.length) {
				results.text(__("No absenteeism submissions match these filters."));
				return;
			}
			$('<p class="text-muted">')
				.text(
					__("{0} submissions · {1} absent entries (counted per shift)", [
						data.reports.length,
						data.total_absent,
					])
				)
				.appendTo(results);
			for (const report of data.reports) {
				const canvases = is_attendance.render_absenteeism(report, data.generated_on);
				canvases.forEach((canvas, i) => {
					const sheet = $('<article class="ea-sheet">').appendTo(results);
					sheet.append(canvas);
					const actions = $('<div class="ea-sheet-actions">').appendTo(sheet);
					$('<button class="btn btn-default">')
						.text(__("Download PNG"))
						.appendTo(actions)
						.on("click", () => {
							canvas.toBlob((blob) => {
								if (!blob) {
									frappe.msgprint(__("Image could not be rendered."));
									return;
								}
								const url = URL.createObjectURL(blob),
									link = document.createElement("a");
								link.download = `${report.name}-${i + 1}.png`;
								link.href = url;
								link.click();
								setTimeout(() => URL.revokeObjectURL(url), 10000);
							}, "image/png");
						});
					$('<button class="btn btn-default">')
						.text(__("Print"))
						.appendTo(actions)
						.on("click", () => this.print(canvases));
					$('<button class="btn btn-default">')
						.text(__("Open Submission"))
						.appendTo(actions)
						.on("click", () => this.open(report.name));
				});
			}
		} finally {
			button.prop("disabled", false);
		}
	}
	print(canvases) {
		const win = window.open("", "_blank");
		if (!win) {
			frappe.msgprint(__("Allow pop-ups to print this report."));
			return;
		}
		win.document.write(
			"<!doctype html><html><head><title>Employee Absenteeism Report</title><style>@page{size:A4;margin:10mm}body{margin:0}img{display:block;max-width:100%;max-height:275mm;margin:auto;break-after:page}img:last-child{break-after:auto}</style></head><body></body></html>"
		);
		win.document.close();
		Promise.all(
			canvases.map(
				(canvas) =>
					new Promise((resolve) => {
						const img = win.document.createElement("img");
						img.onload = resolve;
						img.src = canvas.toDataURL("image/png");
						win.document.body.appendChild(img);
					})
			)
		).then(() => {
			win.focus();
			win.print();
		});
	}
};
