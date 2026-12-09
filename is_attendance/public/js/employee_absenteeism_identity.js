/* global is_attendance */
frappe.provide("is_attendance");

// Both the custom capture page and standard DocType form use this exact lookup.
// Each binding owns a generation so a late response cannot overwrite a newer selection.
is_attendance.bind_absenteeism_identity = function ({ get_employee, set_identity, is_active = () => true }) {
	let generation = 0;
	const binding = {
		pending: Promise.resolve(),
		invalidate() {
			generation++;
			binding.pending = Promise.resolve();
		},
		refresh() {
			const token = ++generation;
			const employee = get_employee() || "";
			const current = () => token === generation && get_employee() === employee && is_active();
			binding.pending = (async () => {
				await set_identity({ employee, employee_name: "", status: employee ? "Loading" : "" });
				if (!employee || !current()) return null;
				try {
					const { message: identity } = await frappe.call({
						method: "is_attendance.controllers.absenteeism.get_employee_identity",
						args: { employee },
					});
					if (!current() || identity.employee !== employee) return null;
					await set_identity(identity);
					return identity;
				} catch (error) {
					if (current()) await set_identity({ employee, employee_name: "", status: "Unavailable" });
					return null;
				}
			})();
			return binding.pending;
		},
	};
	return binding;
};
