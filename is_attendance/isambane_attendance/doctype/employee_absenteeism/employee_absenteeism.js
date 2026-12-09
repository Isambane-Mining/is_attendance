/* global is_attendance */
async function absenteeism_update_identity(frm, cdt, cdn, field, nameField) {
	await frm.__absenteeism_identity_ready;
	const doc = locals[cdt]?.[cdn];
	if (!doc) return;
	const key = `${cdt}:${cdn}:${field}`;
	frm.__absenteeism_bindings ||= new Map();
	if (!frm.__absenteeism_bindings.has(key)) {
		frm.__absenteeism_bindings.set(
			key,
			is_attendance.bind_absenteeism_identity({
				get_employee: () => doc[field] || "",
				is_active: () =>
					cdt === "Employee Absenteeism"
						? frm.doc === doc
						: frm.doc.absent_employees.some((row) => row === doc),
				set_identity: async (identity) => {
					await frappe.model.set_value(cdt, cdn, nameField, identity.employee_name || "");
					if (["Missing", "Inactive", "Left", "Suspended", "Unavailable"].includes(identity.status))
						frappe.show_alert({
							message: __("Employee {0}: {1}", [identity.employee, identity.status]),
							indicator: "orange",
						});
				},
			})
		);
	}
	return frm.__absenteeism_bindings.get(key).refresh();
}

frappe.ui.form.on("Employee Absenteeism", {
	setup(frm) {
		frm.__absenteeism_identity_ready = frappe.require(
			"/assets/is_attendance/js/employee_absenteeism_identity.js"
		);
		const api = "is_attendance.controllers.absenteeism.";
		frm.set_query("site", () => ({ query: api + "site_query" }));
		for (const field of ["supervisor", "controller"])
			frm.set_query(field, () => ({ query: api + "employee_query" }));
		frm.set_query("employee", "absent_employees", () => ({ query: api + "employee_query" }));
	},
	supervisor(frm) {
		return absenteeism_update_identity(frm, frm.doctype, frm.docname, "supervisor", "supervisor_name");
	},
	controller(frm) {
		return absenteeism_update_identity(frm, frm.doctype, frm.docname, "controller", "controller_name");
	},
	async validate(frm) {
		await Promise.all(
			Array.from(frm.__absenteeism_bindings?.values() || [], (binding) => binding.pending)
		);
	},
	refresh(frm) {
		if (!frm.is_new())
			frm.add_custom_button(__("Capture / Report"), () =>
				frappe.set_route("employee-absenteeism-console", frm.doc.name)
			);
	},
});
frappe.ui.form.on("Employee Absence Detail", {
	employee(frm, cdt, cdn) {
		return absenteeism_update_identity(frm, cdt, cdn, "employee", "employee_name");
	},
});
