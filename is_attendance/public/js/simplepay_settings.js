frappe.ui.form.on('SimplePay Settings', {
    refresh(frm) {
        // Do not inherit the user's default Frappe Company on mapping rows.
        for (const table of ['companies', 'leave_types', 'remuneration_mappings']) {
            const grid = frm.fields_dict[table]?.grid;
            if (grid) grid.update_docfield_property('company', 'default', '');
        }

        frm.add_custom_button(__('Test API Connection'), () => {
            frappe.call({
                method: 'is_attendance.controllers.simplepay.test_connection',
                freeze: true,
                callback(r) {
                    const clients = r.message?.clients;
                    frappe.msgprint(__('Connection successful. Accessible clients: {0}', [
                        Array.isArray(clients) ? clients.length : '?'
                    ]));
                }
            });
        }, __('SimplePay'));

        frm.add_custom_button(__('Refresh All SimplePay Mappings'), () => {
            if (frm.is_dirty()) {
                frappe.msgprint(__('Save Settings before refreshing mappings.'));
                return;
            }
            frappe.confirm(
                __('Import SimplePay records and auto-map exact payroll-number matches? Manual mappings are preserved. Only GET requests will be sent to SimplePay.'),
                () => frappe.call({
                    method: 'is_attendance.controllers.simplepay_mapping.refresh_all_mappings',
                    freeze: true,
                    freeze_message: __('Queueing SimplePay import...'),
                    callback(r) {
                        if (r.message?.queued) {
                            frappe.msgprint({
                                title: __('SimplePay Import Queued'),
                                indicator: 'blue',
                                message: __('Reload Settings after the job finishes to inspect mapped and unmapped employees.')
                            });
                        }
                    }
                })
            );
        }, __('SimplePay'));

        frm.add_custom_button(__('Scan Payslip Usage'), () => {
            if (frm.is_dirty()) {
                frappe.msgprint(__('Save Settings before scanning payslips.'));
                return;
            }
            frappe.confirm(
                __('Read each active employee\'s last 3 finalised SimplePay payslips and flag which output lines are in use? Read-only against SimplePay (about one request per employee plus one per payslip).'),
                () => frappe.call({
                    method: 'is_attendance.controllers.simplepay_mapping.queue_payslip_usage_scan',
                    freeze: true,
                    callback(r) {
                        if (r.message?.queued) {
                            frappe.msgprint(__('Payslip usage scan queued. Reload Settings when the background job finishes.'));
                        }
                    }
                })
            );
        }, __('SimplePay'));

        frm.add_custom_button(__('Import Salary Structures'), () => {
            if (frm.is_dirty()) {
                frappe.msgprint(__('Save Settings before importing Salary Structures.'));
                return;
            }
            frappe.confirm(
                __('Create a Salary Structure and Assignment for each mapped SimplePay employee from their SimplePay pay setup? Unchanged setups are skipped; changed setups get a new version. Read-only against SimplePay (one request per employee).'),
                () => frappe.call({
                    method: 'is_attendance.controllers.simplepay_structures.queue_structure_import',
                    freeze: true,
                    callback(r) {
                        if (r.message?.queued) {
                            frappe.msgprint(__('Salary Structure import queued. Results are in the background job log; failures go to Error Log.'));
                        }
                    }
                })
            );
        }, __('SimplePay'));

        frm.add_custom_button(__('Import Salary Slips'), () => {
            if (frm.is_dirty()) {
                frappe.msgprint(__('Save Settings before importing Salary Slips.'));
                return;
            }
            frappe.confirm(
                __('Import every finalised SimplePay payslip not yet imported as a submitted Salary Slip with SimplePay\'s exact figures (not recalculated)? Payslips with unmapped lines or totals that don\'t reconcile are skipped and listed in Error Log. Read-only against SimplePay; can take an hour.'),
                () => frappe.call({
                    method: 'is_attendance.controllers.simplepay_slips.queue_slip_import',
                    freeze: true,
                    callback(r) {
                        if (r.message?.queued) {
                            frappe.msgprint(__('Salary Slip import queued. Skipped payslips are listed in Error Log.'));
                        }
                    }
                })
            );
        }, __('SimplePay'));

        // Offer only Salary Components that fit the row's SimplePay line type. The fixed
        // line type -> component type pairing lives server-side (simplepay_mapping.MAPPABLE_LINE_TYPES).
        frm.set_query('salary_component', 'remuneration_mappings', (doc, cdt, cdn) => ({
            query: 'is_attendance.controllers.simplepay_mapping.salary_component_query',
            filters: { line_type: locals[cdt][cdn].simplepay_item_type || '' }
        }));

        frm.add_custom_button(__('Pull Leave Balances'), () => {
            if (frm.is_dirty()) {
                frappe.msgprint(__('Save Settings before pulling leave balances.'));
                return;
            }
            if (!frm.doc.enabled || !frm.doc.sync_leave_balances) {
                frappe.msgprint(__('Enable SimplePay and Sync Leave Balances, then save Settings before pulling balances.'));
                return;
            }
            frappe.call({
                method: 'is_attendance.controllers.simplepay_balances.refresh_leave_balances',
                freeze: true,
                freeze_message: __('Queueing SimplePay leave balance refresh...'),
                callback(r) {
                    if (r.message?.queued) {
                        frappe.msgprint({
                            title: __('Leave Balance Refresh Queued'),
                            indicator: 'blue',
                            message: __('The balance import was queued. Review its background job result and the SimplePay Employee balance snapshots after it finishes.')
                        });
                    }
                }
            });
        }, __('SimplePay'));

        frm.set_intro(__('SimplePay Client ID controls the Company shown on imported rows. Select Company only in Company Mapping; dependent Company fields update automatically. Employees are mapped only when SimplePay Payroll Number exactly matches an active Employee ID in that company.'));
    }
});

function propagate_simplepay_companies(frm) {
    const byClient = {};
    (frm.doc.companies || []).forEach(row => {
        const id = String(row.simplepay_client_id || '').trim();
        if (id) byClient[id] = row.company || '';
    });
    for (const table of ['leave_types', 'remuneration_mappings']) {
        (frm.doc[table] || []).forEach(row => {
            const id = String(row.simplepay_client_id || '').trim();
            const expected = byClient[id] || '';
            if ((row.company || '') !== expected) {
                frappe.model.set_value(row.doctype, row.name, 'company', expected);
            }
        });
        frm.refresh_field(table);
    }
}

frappe.ui.form.on('SimplePay Company Map', {
    companies_add(frm, cdt, cdn) {
        frappe.model.set_value(cdt, cdn, 'company', '');
    },
    company(frm) {
        propagate_simplepay_companies(frm);
    },
    simplepay_client_id(frm) {
        propagate_simplepay_companies(frm);
    },
    companies_remove(frm) {
        propagate_simplepay_companies(frm);
    }
});

frappe.ui.form.on('SimplePay Leave Type Map', {
    leave_types_add(frm, cdt, cdn) {
        frappe.model.set_value(cdt, cdn, 'company', '');
    }
});

frappe.ui.form.on('SimplePay Remuneration Map', {
    remuneration_mappings_add(frm, cdt, cdn) {
        frappe.model.set_value(cdt, cdn, 'company', '');
    },
    salary_component(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (row.salary_component) {
            frappe.model.set_value(cdt, cdn, 'mapping_status', 'Mapped');
        } else if (row.mapping_status === 'Mapped') {
            frappe.model.set_value(cdt, cdn, 'mapping_status', 'Unmapped');
        }
    }
});
