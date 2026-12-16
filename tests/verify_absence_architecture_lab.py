"""LAB-only permission integration and real, isolated rename/DDL migration tests.

Migration tests redirect only the two parent names to reserved custom DocTypes;
Frappe's actual rename, child/link/permission updates and MariaDB DDL still run.
DDL commits: run this script alone, never alongside transactional LAB tests.
"""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from is_attendance.patches import rename_employee_absence as migration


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


class MigrationLAB(unittest.TestCase):
    old = 'Absence Architecture Test Old'
    new = 'Absence Architecture Test New'
    child = 'Absence Architecture Test Child'
    link = 'Absence Architecture Test Link'
    print_name = 'Absence Architecture Test Print'

    def setUp(self):
        frappe.set_user('Administrator')
        for name in [self.old, self.new, self.child, self.link]:
            self.assertFalse(frappe.db.exists('DocType', name), 'Reserved migration fixture already exists')
        self.assertFalse(frappe.db.exists('Print Format', self.print_name))
        # Restrict redirection to this module: no real operational DocType is renamed.
        mapping = {'Employee Absenteeism':self.old, 'Employee Absence':self.new}
        def mapped(value): return mapping.get(value, value)
        class DB:
            def commit(_): return frappe.db.commit()
            def exists(_, dt, name): return frappe.db.exists(dt, mapped(name))
            def has_column(_, dt, column): return frappe.db.has_column(mapped(dt), column)
            def sql(_, sql): return frappe.db.sql(sql.replace('`tabEmployee Absence`', '`tab'+self.new+'`'))
        proxy = SimpleNamespace(db=DB(), flags=frappe.flags, throw=frappe.throw,
            rename_doc=lambda dt, old, new, **kw: frappe.rename_doc(dt, mapped(old), mapped(new), **kw),
            clear_cache=lambda doctype: frappe.clear_cache(doctype=mapped(doctype)))
        self.redirect = patch.object(migration, 'frappe', proxy)
        self.redirect.start()

    def tearDown(self):
        self.redirect.stop()
        frappe.set_user('Administrator')
        if frappe.db.exists('Print Format', self.print_name):
            frappe.delete_doc('Print Format', self.print_name, force=True, delete_permanently=True)
        # Remove exact synthetic references before removing their custom metadata/tables.
        for dt in [self.link, self.new, self.old, self.child]:
            if frappe.db.exists('DocType', dt):
                frappe.db.delete(dt)
                frappe.delete_doc('DocType', dt, force=True, delete_permanently=True)
        frappe.db.delete('Comment', {'reference_doctype':'DocType', 'reference_name':['in', [self.old,self.new,self.child,self.link]]})
        frappe.db.commit()
        # Frappe retains tables on DocType deletion; these exact fixture tables
        # must also be dropped so subsequent rename scenarios start cleanly.
        for dt in [self.link, self.new, self.old, self.child]:
            frappe.db.sql('DROP TABLE IF EXISTS `tab' + dt + '`')

    def doctype(self, name, **values):
        values.setdefault('fields', [dict(fieldname='value', fieldtype='Data', label='Value')])
        return frappe.get_doc(dict(doctype='DocType', name=name, module='Isambane Attendance',
            custom=1, **values)).insert()

    def fixture(self):
        self.doctype(self.child, istable=1)
        self.doctype(self.old, is_submittable=1, fields=[
            dict(fieldname='rows', fieldtype='Table', options=self.child, label='Rows')],
            permissions=[dict(role='Control Clerk', read=1, write=1, create=1, submit=1)])
        self.doctype(self.link, fields=[dict(fieldname='absence', fieldtype='Link', options=self.old, label='Absence')])
        for name, status in [('ABS-ARCH-DRAFT',0), ('ABS-ARCH-SUBMITTED',1)]:
            doc = frappe.get_doc(dict(doctype=self.old, name=name, rows=[dict(value='historical reason')])).insert(set_name=name)
            if status: doc.submit()
        self.history = {d.name: d.as_dict() for d in [frappe.get_doc(self.old,n)
            for n in ['ABS-ARCH-DRAFT','ABS-ARCH-SUBMITTED']]}
        frappe.get_doc(dict(doctype=self.link, name='ABS-ARCH-LINK', absence='ABS-ARCH-SUBMITTED')).insert(set_name='ABS-ARCH-LINK')
        frappe.get_doc(dict(doctype='Print Format', name=self.print_name, doc_type=self.old,
            custom_format=1, print_format_type='Jinja', html='{{ doc.name }}')).insert()
        frappe.db.commit()

    def test_rename_preserves_history_links_permissions_print_and_rerun(self):
        self.fixture()
        previous = frappe.flags.in_patch
        migration.execute()
        self.assertEqual(frappe.flags.in_patch, previous)
        self.assertFalse(frappe.db.exists('DocType', self.old))
        self.assertEqual(frappe.get_meta(self.link).get_field('absence').options, self.new)
        self.assertEqual(frappe.db.get_value(self.link,'ABS-ARCH-LINK','absence'),'ABS-ARCH-SUBMITTED')
        self.assertEqual(frappe.db.get_value('Print Format', self.print_name, 'doc_type'), self.new)
        self.assertTrue(any(p.role=='Control Clerk' and p.submit for p in frappe.get_meta(self.new).permissions))
        for name, before in self.history.items():
            after = frappe.get_doc(self.new, name)
            self.assertEqual(after.docstatus, before.docstatus)
            self.assertEqual(after.modified, before.modified)
            self.assertEqual([(r.name,r.value,r.parent,r.parenttype) for r in after.rows],
                [(r.name,r.value,name,self.new) for r in before.rows])
            self.assertEqual(frappe.db.get_value(self.new,name,'legacy_absence_record'),1)
            self.assertIn(name, frappe.get_print(self.new,name,print_format=self.print_name))
        frappe.db.sql('INSERT INTO `tab'+self.new+'` (name,docstatus) VALUES (%s,0)', 'ABS-ARCH-AFTER')
        frappe.db.commit()
        migration.execute()
        self.assertEqual(frappe.db.get_value(self.new,'ABS-ARCH-AFTER','legacy_absence_record'),0)
        self.assertEqual(frappe.db.get_value(self.new,'ABS-ARCH-DRAFT','legacy_absence_record'),1)

    def test_fresh_install_and_rerun_after_model_sync(self):
        migration.execute()
        self.assertFalse(frappe.db.exists('DocType', self.new))
        self.doctype(self.new, fields=[dict(fieldname='legacy_absence_record', fieldtype='Check', label='Historical Record', default='0')])
        frappe.get_doc(dict(doctype=self.new,name='ABS-ARCH-FRESH')).insert(set_name='ABS-ARCH-FRESH')
        frappe.db.commit()
        migration.execute(); migration.execute()
        self.assertEqual(frappe.db.get_value(self.new,'ABS-ARCH-FRESH','legacy_absence_record'),0)

    def test_resume_after_rename_and_after_marker_ddl(self):
        self.fixture()
        frappe.flags.in_patch = True
        try: frappe.rename_doc('DocType', self.old, self.new, force=True)
        finally: frappe.flags.in_patch = False
        # A new patch invocation begins with a committed transaction.
        frappe.db.commit()
        migration.execute()
        self.assertEqual(frappe.db.get_value(self.new,'ABS-ARCH-DRAFT','legacy_absence_record'),1)
        frappe.db.sql('ALTER TABLE `tab'+self.new+'` ALTER COLUMN legacy_absence_record SET DEFAULT 1')
        migration.execute()
        frappe.db.sql('INSERT INTO `tab'+self.new+'` (name,docstatus) VALUES (%s,0)', 'ABS-ARCH-RESUMED')
        self.assertEqual(frappe.db.get_value(self.new,'ABS-ARCH-RESUMED','legacy_absence_record'),0)

    def test_collision_fails_without_merging(self):
        self.doctype(self.old); self.doctype(self.new)
        with self.assertRaises(frappe.ValidationError): migration.execute()
        self.assertTrue(frappe.db.exists('DocType',self.old))
        self.assertTrue(frappe.db.exists('DocType',self.new))


if __name__ == '__main__':
    os.chdir('/home/juan/juan-bench/sites')
    frappe.init(site='juan.isambane.co.za'); frappe.connect()
    try:
        assert frappe.local.site == 'juan.isambane.co.za'
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__)))
    finally:
        frappe.db.rollback(); frappe.destroy()
    raise SystemExit(not result.wasSuccessful())
