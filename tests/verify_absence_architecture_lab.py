"""LAB-only absence permission integration; synthetic changes roll back."""
import os
import unittest

import frappe


class PermissionsLAB(unittest.TestCase):
    def setUp(self):
        frappe.set_user('Administrator')
        frappe.db.savepoint('absence_architecture')
        self.users = []
        from is_attendance.controllers import absenteeism
        self.api = absenteeism
        self.docs = {branch: frappe.get_doc(self.api.save_submission(dict(
            site=branch, date='2098-12-24', shift='Day', absent_employees=[])))
            for branch in ['Koppie', 'Bankfontein']}

    def tearDown(self):
        frappe.set_user('Administrator')
        frappe.db.rollback(save_point='absence_architecture')
        for user in self.users:
            frappe.clear_cache(user=user)

    def user(self, role, branches=(), native=()):
        user = 'absence-architecture-' + role.lower().replace(' ', '-') + '@example.invalid'
        self.assertFalse(frappe.db.exists('User', user), 'Reserved test user already exists')
        frappe.get_doc(dict(doctype='User', email=user, first_name='Architecture Test',
                            send_welcome_email=0, roles=[dict(role=role)])).insert()
        self.users.append(user)
        for branch in branches:
            frappe.get_doc(dict(doctype='IS Attendance User Branch', parent='IS Attendance Settings',
                parenttype='IS Attendance Settings', parentfield='hr_per_branch',
                user=user, branch=branch)).insert(ignore_permissions=True)
        for branch in native:
            frappe.get_doc(dict(doctype='User Permission', user=user, allow='Branch',
                for_value=branch, applicable_for='Employee Absence', apply_to_all_doctypes=0)).insert()
        frappe.clear_cache(user=user)
        frappe.set_user(user)
        return user

    def assert_scope(self, expected):
        names = set(frappe.get_list('Employee Absence', filters={'date':'2098-12-24'}, pluck='name'))
        self.assertEqual(names, {self.docs[b].name for b in expected})
        for branch, doc in self.docs.items():
            self.assertEqual(bool(frappe.has_permission(doc.doctype, 'read', doc=doc)), branch in expected)
            if branch not in expected:
                with self.assertRaises(frappe.PermissionError):
                    doc.check_permission('read')
                with self.assertRaises(frappe.PermissionError):
                    self.api.load_submission(doc.name)

    def test_responsibility_and_direct_form_roles(self):
        for role in ['Production Supervisor', 'Control Clerk', 'Payroll Manager', 'Production Manager']:
            with self.subTest(role=role):
                user = self.user(role, ['Koppie'])
                self.assert_scope(['Koppie'])
                capture = role in ['Production Supervisor', 'Control Clerk']
                doc = frappe.get_doc('Employee Absence', self.docs['Koppie'].name)
                for ptype in ['create', 'write', 'submit']:
                    self.assertEqual(bool(frappe.has_permission(doc.doctype, ptype, doc=doc)), capture)
                if capture:
                    doc.save()
                    doc.set('operator_availability', [dict(asset_category=c, operator_count=0)
                        for c in self.api.EQUIPMENT_CATEGORIES])
                    doc.save(); doc.submit()
                    self.assertEqual(doc.docstatus, 1)
                    # Revert within this test's transaction for the next capture role.
                    frappe.set_user('Administrator')
                    frappe.db.set_value(doc.doctype, doc.name, 'docstatus', 0)
                    frappe.db.sql('UPDATE `tabEmployee Operator Availability` SET docstatus=0 WHERE parent=%s', doc.name)
                else:
                    with self.assertRaises(frappe.PermissionError): doc.save()
                    with self.assertRaises(frappe.PermissionError): doc.submit()
                frappe.set_user('Administrator')

    def test_intersection_and_disjoint_denies_everything(self):
        self.user('Control Clerk', ['Koppie'], ['Bankfontein'])
        self.assert_scope([])
        self.assertEqual(self.api.allowed_sites(), [])
        with self.assertRaises(frappe.PermissionError):
            self.api.save_submission(dict(site='Bankfontein', date='2098-12-25', shift='Day', absent_employees=[]))

    def test_native_permissions_alone(self):
        self.user('Control Clerk', native=['Koppie'])
        self.assert_scope(['Koppie'])

    def test_no_branch_configuration_preserves_unrestricted_fallback(self):
        self.user('Payroll Manager')
        self.assert_scope(['Koppie', 'Bankfontein'])


if __name__ == '__main__':
    os.chdir('/home/juan/juan-bench/sites')
    frappe.init(site='juan.isambane.co.za'); frappe.connect()
    try:
        assert frappe.local.site == 'juan.isambane.co.za'
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__)))
    finally:
        frappe.db.rollback(); frappe.destroy()
    raise SystemExit(not result.wasSuccessful())
