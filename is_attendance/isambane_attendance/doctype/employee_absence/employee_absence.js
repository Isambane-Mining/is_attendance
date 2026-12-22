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
					cdt === "Employee Absence"
						? frm.doc === doc
						: (frm.doc[cdt === "Employee Multi Skilled Allocation" ? "multi_skilled_allocations" : "absent_employees"] || []).includes(doc),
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

async function absenteeism_populate_availability(frm) {
    const doc = frm.doc;
    if (!frm.is_new() || doc.operator_availability?.length) return;
    // Reuse the verified mining masters and canonical order from the scoped lookup.
    const { message: categories } = await frappe.call({
        method: "is_attendance.controllers.absenteeism.category_query",
        args: { doctype: "Asset Category", txt: "", searchfield: "name", start: 0, page_len: 9 },
    });
    // A navigation or a user-supplied new-document table must win over a late lookup.
    if (frm.doc !== doc || !frm.is_new() || doc.operator_availability?.length) return;
    if (categories.length !== 9) {
        frappe.throw(__("The nine mining Asset Categories must exist before creating a report."));
    }
    for (const [asset_category] of categories)
        frm.add_child("operator_availability", { asset_category, operator_count: 0 });
    frm.refresh_field("operator_availability");
}

frappe.ui.form.on("Employee Absence", {
    onload(frm) {
        if (frm.is_new() && !frm.doc.date) frm.set_value("date", frappe.datetime.get_today());
        return (frm.__operator_availability_ready = absenteeism_populate_availability(frm));
    },
	setup(frm) {
        const availability = frm.fields_dict.operator_availability.grid;
        availability.cannot_add_rows = true;
        availability.df.cannot_add_rows = true;
        availability.df.cannot_delete_rows = true;
		frm.__absenteeism_identity_ready = frappe.require(
			"/assets/is_attendance/js/employee_absenteeism_identity.js"
		);
		const api = "is_attendance.controllers.absenteeism.";
		frm.set_query("site", () => ({ query: api + "site_query" }));
		for (const field of ["supervisor", "controller"])
			frm.set_query(field, () => ({ query: api + "employee_query" }));
		frm.set_query("employee", "absent_employees", () => ({ query: api + "employee_query" }));
        frm.set_query("employee", "multi_skilled_allocations", () => ({ query: api + "employee_query" }));
        frm.set_query("allocated_to", "multi_skilled_allocations", () => ({ query: api + "category_query" }));
        for (const table of ["operator_availability", "absent_employees"])
            frm.set_query("asset_category", table, () => ({ query: api + "category_query" }));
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
        // Keep the predefined category rows in order; counts remain normal editable cells.
        frm.fields_dict.operator_availability.grid.grid_sortable?.option("disabled", true);
        frm.fields_dict.absent_employees.grid.update_docfield_property("asset_category", "reqd", !frm.doc.legacy_absence_record);
        // Only existing historical reasons are added to this form's options.
        const reasons = [...new Set(["", "Illness", "AWOP", "Leave", ...(frm.doc.legacy_absence_record ? frm.doc.absent_employees.map(r => r.absence_type) : [])])];
        frm.fields_dict.absent_employees.grid.update_docfield_property("absence_type", "options", reasons.join("\n"));
        frm.fields_dict.absent_employees.grid.update_docfield_property("remarks", "hidden", !frm.doc.legacy_absence_record);
		if (!frm.is_new())
			frm.add_custom_button(__("Report"), () =>
				frappe.set_route("employee-absenteeism-console", frm.doc.name)
			);
	},
});
frappe.ui.form.on("Employee Absence Detail", {
	employee(frm, cdt, cdn) {
		return absenteeism_update_identity(frm, cdt, cdn, "employee", "employee_name");
	},
});

frappe.ui.form.on("Employee Multi Skilled Allocation", {
    employee(frm, cdt, cdn) {
        return absenteeism_update_identity(frm, cdt, cdn, "employee", "employee_name");
    },
});
