"""Integration acceptance checks. LAB only; all synthetic data is rolled back."""
import os
import unittest

import frappe


class AbsenteeismLAB(unittest.TestCase):
    def setUp(self):
        frappe.set_user('Administrator')
        frappe.db.savepoint('absenteeism_test')
        self.employees = frappe.get_all('Employee', filters={'branch': 'Koppie'}, pluck='name', limit=3)
        self.assertEqual(len(self.employees), 3)
        from is_attendance.controllers import absenteeism
        self.api = absenteeism
        self.payload = dict(site='Koppie', date='2098-12-01', shift='Day',
                            supervisor=self.employees[0], controller=self.employees[1],
                            absent_employees=[dict(employee=e, absence_type='Sick Leave', remarks='Test only')
                                              for e in self.employees[:2]])

    def tearDown(self):
        frappe.set_user('Administrator')
        frappe.db.rollback(save_point='absenteeism_test')
        frappe.clear_cache(user='absenteeism-capture@example.invalid')
        frappe.clear_cache(user='absenteeism-view@example.invalid')

    def user(self, name, role):
        email = 'absenteeism-' + name + '@example.invalid'
        if not frappe.db.exists('User', email):
            frappe.get_doc(dict(doctype='User', email=email, first_name='Absenteeism Test',
                                send_welcome_email=0, user_type='System User',
                                roles=[dict(role=role)])).insert(ignore_permissions=True)
        return email

    def test_identity_resolution_and_missing_employee(self):
        identity = self.api.get_employee_identity(self.employees[0])
        self.assertEqual(identity['employee'], self.employees[0])
        self.assertEqual(identity['employee_name'], frappe.db.get_value('Employee', self.employees[0], 'employee_name'))
        self.assertEqual(identity['status'], frappe.db.get_value('Employee', self.employees[0], 'status'))
        self.assertEqual(self.api.get_employee_identity('_MISSING_ABSENTEEISM_EMPLOYEE')['status'], 'Missing')
        self.assertEqual(self.api.get_employee_identity('')['employee_name'], '')
        inactive = frappe.db.get_value('Employee', {'status':'Inactive'}, 'name')
        if inactive:
            self.assertTrue(self.api.get_employee_identity(inactive)['employee_name'])
            self.assertEqual(self.api.get_employee_identity(inactive)['status'], 'Inactive')

    def test_identity_permissions(self):
        user = self.user('capture', 'Production Supervisor')
        frappe.get_doc(dict(doctype='IS Attendance User Branch', parent='IS Attendance Settings',
                            parenttype='IS Attendance Settings', parentfield='hr_per_branch',
                            user=user, branch='Bankfontein')).insert(ignore_permissions=True)
        frappe.set_user(user)
        with self.assertRaises(frappe.PermissionError):
            self.api.get_employee_identity(self.employees[0])
        frappe.set_user(self.user('view', 'Payroll Manager'))
        with self.assertRaises(frappe.PermissionError):
            self.api.get_employee_identity(self.employees[0])
        frappe.set_user('Guest')
        with self.assertRaises(frappe.PermissionError):
            self.api.get_employee_identity(self.employees[0])

    def test_date_shift_names_and_cross_site_sequence(self):
        first = self.api.save_submission(self.payload)
        self.assertRegex(first['name'], r'^ABS-2098-12-01-DAY-\d{5,}$')
        other = dict(self.payload, site='Bankfontein')
        second = self.api.save_submission(other)
        self.assertEqual(int(second['name'].rsplit('-',1)[1]), int(first['name'].rsplit('-',1)[1])+1)
        night = self.api.save_submission(dict(self.payload, shift='Night'))
        self.assertRegex(night['name'], r'^ABS-2098-12-01-NIGHT-\d{5,}$')
        first['date'] = '2098-12-04'
        first['shift'] = 'Night'
        edited = self.api.save_submission(first)
        self.assertEqual(edited['name'], first['name'])

    def test_saved_submission_search_metadata_and_scope(self):
        saved = self.api.save_submission(self.payload)
        rows = self.api.submission_query('Employee Absenteeism', saved['name'], 'name', 0, 10)
        self.assertEqual(rows[0][0], saved['name'])
        self.assertEqual(rows[0][1], 'Koppie')
        self.assertEqual(str(rows[0][2]), '2098-12-01')
        self.assertEqual(rows[0][3], 'Day')
        user = self.user('view', 'Payroll Manager')
        frappe.get_doc(dict(doctype='IS Attendance User Branch', parent='IS Attendance Settings',
                            parenttype='IS Attendance Settings', parentfield='hr_per_branch',
                            user=user, branch='Bankfontein')).insert(ignore_permissions=True)
        frappe.set_user(user)
        self.assertFalse(self.api.submission_query('Employee Absenteeism', saved['name'], 'name', 0, 10))

    def test_client_names_are_not_authoritative(self):
        self.payload['supervisor_name'] = 'FORGED NAME'
        self.payload['controller_name'] = 'FORGED NAME'
        self.payload['absent_employees'][0]['employee_name'] = 'FORGED NAME'
        saved = self.api.save_submission(self.payload)
        self.assertEqual(saved['supervisor_name'], self.api.get_employee_identity(self.payload['supervisor'])['employee_name'])
        self.assertEqual(saved['controller_name'], self.api.get_employee_identity(self.payload['controller'])['employee_name'])
        self.assertEqual(saved['absent_employees'][0]['employee_name'], self.api.get_employee_identity(self.employees[0])['employee_name'])

    def test_employee_user_permission_applies_to_exact_lookup(self):
        user = self.user('capture', 'Production Supervisor')
        frappe.get_doc(dict(doctype='User Permission', user=user, allow='Employee',
                            for_value=self.employees[0], apply_to_all_doctypes=1)).insert(ignore_permissions=True)
        frappe.clear_cache(user=user)
        frappe.set_user(user)
        self.assertTrue(self.api.get_employee_identity(self.employees[0])['employee_name'])
        with self.assertRaises(frappe.PermissionError):
            self.api.get_employee_identity(self.employees[1])
        with self.assertRaises(frappe.PermissionError):
            self.api.save_submission(self.payload)

    def test_schema_available(self):
        self.assertTrue(frappe.db.exists('DocType', 'Employee Absenteeism'))
        self.assertTrue(frappe.db.exists('DocType', 'Employee Absence Detail'))

    def test_create_edit_counts_and_no_hr_side_effects(self):
        doctypes = ['Employee', 'Attendance', 'Leave Application', 'Salary Slip', 'Employee Checkin']
        counts = {dt: frappe.db.count(dt) for dt in doctypes}
        saved = self.api.save_submission(self.payload)
        self.assertEqual(saved['total_absent'], 2)
        self.assertEqual(len(saved['absent_employees']), 2)
        self.assertTrue(saved['supervisor_name'])
        self.assertTrue(saved['absent_employees'][0]['employee_name'])
        saved['absent_employees'][0]['remarks'] = 'Edited'
        saved['absent_employees'][0]['absence_type'] = 'Other'
        edited = self.api.save_submission(saved)
        self.assertEqual(edited['name'], saved['name'])
        self.assertEqual(self.api.load_submission(saved['name'])['absent_employees'][0]['remarks'], 'Edited')
        self.assertEqual(counts, {dt: frappe.db.count(dt) for dt in doctypes})
        stale = saved.copy()
        stale['modified'] = '2001-01-01 00:00:00'
        with self.assertRaises(frappe.TimestampMismatchError):
            self.api.save_submission(stale)

    def test_duplicate_employee(self):
        self.payload['absent_employees'][1]['employee'] = self.employees[0]
        with self.assertRaises(frappe.ValidationError):
            self.api.save_submission(self.payload)

    def test_duplicate_submission_and_unique_database_constraint(self):
        saved = self.api.save_submission(self.payload)
        self.assertEqual(self.api.find_submission('Koppie', self.payload['date'], 'Day'), saved['name'])
        with self.assertRaises(frappe.DuplicateEntryError):
            self.api.save_submission(self.payload)
        other = self.payload.copy()
        other['shift'] = 'Night'
        second = self.api.save_submission(other)
        from MySQLdb import IntegrityError
        with self.assertRaises(IntegrityError):
            frappe.db.set_value('Employee Absenteeism', second['name'], 'submission_key', saved['submission_key'])

    def test_required_fields_and_types(self):
        for key in ('site', 'date', 'shift', 'supervisor', 'controller', 'absent_employees'):
            with self.subTest(field=key):
                data = self.payload.copy()
                data[key] = None
                with self.assertRaises(frappe.ValidationError):
                    self.api.save_submission(data)
        self.payload['absent_employees'][0]['absence_type'] = 'Invalid'
        with self.assertRaises(frappe.ValidationError):
            self.api.save_submission(self.payload)

    def test_report_filters_and_empty(self):
        self.api.save_submission(self.payload)
        self.payload['shift'] = 'Night'
        self.payload['absent_employees'] = self.payload['absent_employees'][:1]
        self.api.save_submission(self.payload)
        report = self.api.generate_report('2098-12-01', '2098-12-01', site='Koppie', shift='All')
        self.assertEqual(len(report['reports']), 2)
        self.assertEqual(report['total_absent'], 3)
        self.assertEqual(len(self.api.generate_report('2098-12-01', '2098-12-01', shift='Night')['reports']), 1)
        self.assertEqual(self.api.generate_report('2098-12-01', '2098-12-01', site='Bankfontein')['reports'], [])
        self.assertEqual(self.api.generate_report('2098-11-01', '2098-11-30')['reports'], [])
        with self.assertRaises(frappe.ValidationError):
            self.api.generate_report('2098-12-02', '2098-12-01')
        with self.assertRaises(frappe.ValidationError):
            self.api.generate_report('2098-12-01', '2098-12-02', shift='Bad')

    def test_permissions_supervisor_and_management(self):
        capturer = self.user('capture', 'Production Supervisor')
        manager = self.user('view', 'Payroll Manager')
        frappe.set_user(capturer)
        self.assertTrue(self.api.capabilities()['can_capture'])
        saved = self.api.save_submission(self.payload)
        self.assertTrue(self.api.employee_query('Employee', '', 'name', 0, 10))
        self.assertTrue(self.api.site_query('Branch', 'Kopp', 'name', 0, 10))
        saved['absent_employees'][0]['remarks'] = 'Supervisor edit'
        self.api.save_submission(saved)
        frappe.set_user(manager)
        self.assertFalse(self.api.capabilities()['can_capture'])
        self.assertEqual(len(self.api.generate_report('2098-12-01', '2098-12-01')['reports']), 1)
        self.assertEqual(self.api.load_submission(saved['name'])['name'], saved['name'])
        with self.assertRaises(frappe.PermissionError):
            self.api.save_submission(saved)
        with self.assertRaises(frappe.PermissionError):
            self.api.employee_query('Employee', '', 'name', 0, 10)
        frappe.set_user('Guest')
        for action in [self.api.capabilities, lambda: self.api.generate_report('2098-12-01', '2098-12-01'),
                       lambda: self.api.load_submission(saved['name']), lambda: self.api.save_submission(self.payload)]:
            with self.assertRaises(frappe.PermissionError):
                action()

    def test_branch_scope_applies_to_capture_search_load_and_reports(self):
        saved = self.api.save_submission(self.payload)
        user = self.user('capture', 'Production Supervisor')
        frappe.get_doc(dict(doctype='IS Attendance User Branch', parent='IS Attendance Settings',
                            parenttype='IS Attendance Settings', parentfield='hr_per_branch', user=user,
                            branch='Bankfontein')).insert(ignore_permissions=True)
        frappe.set_user(user)
        self.assertEqual(self.api.generate_report('2098-12-01', '2098-12-01')['reports'], [])
        self.assertEqual(self.api.site_query('Branch', 'Kopp', 'name', 0, 10), ())
        for row in self.api.employee_query('Employee', '', 'name', 0, 10):
            self.assertEqual(row[2], 'Bankfontein')
        for action in [lambda: self.api.load_submission(saved['name']),
                       lambda: self.api.find_submission('Koppie', self.payload['date'], 'Day'),
                       lambda: self.api.save_submission(self.payload)]:
            with self.assertRaises(frappe.PermissionError):
                action()

    def test_user_permissions_intersect_branch_responsibility(self):
        user = self.user('capture', 'Production Supervisor')
        frappe.get_doc(dict(doctype='IS Attendance User Branch', parent='IS Attendance Settings',
                            parenttype='IS Attendance Settings', parentfield='hr_per_branch',
                            user=user, branch='Koppie')).insert(ignore_permissions=True)
        frappe.get_doc(dict(doctype='User Permission', user=user, allow='Branch',
                            for_value='Bankfontein', apply_to_all_doctypes=1)).insert(ignore_permissions=True)
        frappe.clear_cache(user=user)
        frappe.set_user(user)
        self.assertEqual(self.api.allowed_sites(), [])
        self.assertFalse(self.api.site_query('Branch', '', 'name', 0, 10))
        self.assertFalse(self.api.employee_query('Employee', '', 'name', 0, 10))
        with self.assertRaises(frappe.PermissionError):
            self.api.save_submission(self.payload)

    def test_authenticated_user_without_absenteeism_role_denied(self):
        user = self.user('ordinary', 'Employee')
        try:
            frappe.set_user(user)
            for action in [self.api.capabilities, lambda: self.api.save_submission(self.payload),
                           lambda: self.api.generate_report('2098-12-01', '2098-12-01')]:
                with self.assertRaises(frappe.PermissionError):
                    action()
        finally:
            frappe.clear_cache(user=user)

    def test_remark_length_limit(self):
        self.payload['absent_employees'][0]['remarks'] = 'x' * 1001
        with self.assertRaises(frappe.ValidationError):
            self.api.save_submission(self.payload)


if __name__ == '__main__':
    os.chdir('/home/juan/juan-bench/sites')
    frappe.init(site='juan.isambane.co.za')
    frappe.connect()
    frappe.set_user('Administrator')
    try:
        assert frappe.local.site == 'juan.isambane.co.za'
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AbsenteeismLAB))
    finally:
        frappe.db.rollback()
        frappe.destroy()
    raise SystemExit(not result.wasSuccessful())
