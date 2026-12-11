"""Run existing Clocking Adjustment regressions on LAB without test bootstrap/commits.

Invoke individual unittest cases so Frappe's class-level master-data bootstrap never
runs. Every case's test data (including its synthetic Employee) is rolled back.
"""
import os
import unittest

import frappe

os.chdir('/home/juan/juan-bench/sites')
frappe.init(site='juan.isambane.co.za')
frappe.connect()
frappe.set_user('Administrator')
frappe.flags.in_test = True
try:
    assert frappe.local.site == 'juan.isambane.co.za'
    from is_attendance.isambane_attendance.doctype.clocking_adjustment.test_clocking_adjustment import IntegrationTestClockingAdjustment
    result = unittest.TestResult()
    for name in unittest.defaultTestLoader.getTestCaseNames(IntegrationTestClockingAdjustment):
        frappe.set_user('Administrator')
        try:
            # Existing test fixture predates LAB's mandatory employee_number field.
            company = frappe.db.get_value('Company', {}, 'name')
            department = frappe.db.get_value('Department', {'company': company}, 'name')
            frappe.get_doc(dict(doctype='Employee', first_name='_Test Clocking Adjustment Employee',
                                employee_number='ABS-REGRESSION', company=company, department=department,
                                date_of_birth='1990-01-01', date_of_joining='2020-01-01',
                                gender='Male', status='Active')).insert(ignore_permissions=True)
            IntegrationTestClockingAdjustment(name).run(result)
        finally:
            frappe.db.rollback()
    for test, trace in result.errors + result.failures:
        print(test, trace)
    print(f'Existing Clocking Adjustment: {result.testsRun} tests, {len(result.failures)} failures, {len(result.errors)} errors, {len(result.skipped)} skipped. All test data rolled back.')
finally:
    frappe.db.rollback()
    frappe.destroy()
raise SystemExit(not result.wasSuccessful())
