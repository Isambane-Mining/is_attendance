// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

frappe.ui.form.on("Watch Group", {
	refresh(frm) {
		frm.add_custom_button(
			__("Add by Designation / Branch..."),
			() => watch_group_add_by_criteria(frm),
			__("Add Employees")
		);
	},
});

function watch_group_add_by_criteria(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Add Employees by Designation / Branch"),
		fields: [
			{
				fieldname: "designation",
				label: __("Designation"),
				fieldtype: "Link",
				options: "Designation",
			},
			{
				fieldname: "branch",
				label: __("Branch"),
				fieldtype: "Link",
				options: "Branch",
			},
			{
				fieldname: "help",
				fieldtype: "HTML",
				options: `<p class="text-muted">${__(
					"Leave one blank to match on the other alone, or fill both to match employees with both at once. Only Active employees are matched; anyone already on the Employees table below is skipped."
				)}</p>`,
			},
		],
		primary_action_label: __("Add"),
		primary_action: (values) => {
			if (!values.designation && !values.branch) {
				frappe.msgprint(__("Give a Designation, a Branch, or both."));
				return;
			}

			frappe.call({
				method:
					"is_attendance.isambane_attendance.doctype.watch_group.watch_group.get_matching_employees",
				args: { designation: values.designation, branch: values.branch },
				freeze: true,
				callback: (r) => {
					const matches = r.message || [];
					const existing = new Set((frm.doc.employees || []).map((row) => row.employee));
					let added = 0;

					for (const match of matches) {
						if (existing.has(match.employee)) continue;
						const row = frm.add_child("employees");
						row.employee = match.employee;
						row.full_name = match.employee_name;
						existing.add(match.employee);
						added += 1;
					}

					frm.refresh_field("employees");
					dialog.hide();

					if (added) {
						frappe.show_alert({
							message: __("Added {0} employee(s) - {1} already on the list.", [
								added,
								matches.length - added,
							]),
							indicator: "green",
						});
					} else {
						frappe.show_alert({
							message: __("No new employees matched - {0} already on the list.", [matches.length]),
							indicator: "orange",
						});
					}
				},
			});
		},
	});

	dialog.show();
}
