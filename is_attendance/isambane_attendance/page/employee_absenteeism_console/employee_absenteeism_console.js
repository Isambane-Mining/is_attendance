/* global is_attendance */
frappe.provide("is_attendance");
frappe.pages["employee-absenteeism-console"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Employee Absence"),
		single_column: true,
	});
	wrapper.absenteeism = new is_attendance.EmployeeAbsenteeism(page);
};
frappe.pages["employee-absenteeism-console"].on_page_show = function (wrapper) {
	const name = frappe.get_route()[1];
	if (name && wrapper.absenteeism)
		wrapper.absenteeism.ready.then(() => wrapper.absenteeism.showReport(name));
};
is_attendance.EmployeeAbsenteeism = class {
	constructor(page) {
		this.page = page;
		this.filters = {};
		this.api = "is_attendance.controllers.absenteeism.";
		this.ready = this.setup();
	}
	async call(method, args = {}) {
		return (await frappe.call({ method: this.api + method, args })).message;
	}
	async setup() {
		await this.call("capabilities");
		await frappe.require("/assets/is_attendance/js/employee_absenteeism_report.js");
		this.root = $(`<div class="ea-module">
			<section class="ea-report" aria-label="${__("Report")}">
				<div class="ea-filters"></div>
				<button class="btn btn-primary ea-generate">${__("Generate Report")}</button>
				<div class="ea-results" aria-live="polite"><p class="text-muted">${__(
					"Choose filters and generate a report to preview it here."
				)}</p></div>
			</section>
		</div>`).appendTo(this.page.main);
		this.root.data("absenteeism", this);
		this.root.prepend(`<style>
		.ea-module{width:100%;padding:20px;background:var(--card-bg);border:1px solid var(--border-color);border-radius:10px;margin:12px 0}
		.ea-filters{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px 20px}
		.ea-results{margin-top:24px}.ea-sheet{margin:18px 0 30px}
		.ea-sheet canvas{width:100%;height:auto;display:block;border:1px solid #81909c}
		.ea-sheet-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:12px}
		@media(max-width:700px){.ea-module{padding:12px}.ea-filters{grid-template-columns:1fr}.ea-sheet-actions{flex-wrap:wrap}}
		</style>`);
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
		this.root.find(".ea-generate").on("click", () => this.generate());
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
	values(controls) {
		return Object.fromEntries(
			Object.entries(controls).map(([key, control]) => [key, control.get_value()])
		);
	}
	async showReport(name) {
		// Existing document links retain their context through the same scoped read API.
		const doc = await this.call("load_submission", { name });
		if (frappe.get_route()[1] !== name) return;
		for (const [key, value] of Object.entries({
			site: doc.site, from_date: doc.date, to_date: doc.date, shift: doc.shift,
		})) await this.filters[key].set_value(value);
		return this.generate();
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
						.on("click", () => frappe.set_route("Form", "Employee Absence", report.name));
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
