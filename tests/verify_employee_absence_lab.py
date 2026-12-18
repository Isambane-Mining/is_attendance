"""LAB-only operational absence workflow tests; all synthetic changes rolled back."""
import os
import unittest
import frappe

class EmployeeAbsenceLAB(unittest.TestCase):
    def setUp(self):
        frappe.set_user('Administrator')
        frappe.db.savepoint('absence_workflow')
        from is_attendance.controllers import absenteeism
        self.api = absenteeism
        employees = frappe.get_all('Employee', filters={'branch':'Koppie'}, pluck='name', limit=3)
        self.payload = dict(site='Koppie', date='2098-12-20', shift='Day',
                            operator_availability=[dict(asset_category=c, operator_count=i)for i,c in enumerate(absenteeism.EQUIPMENT_CATEGORIES)],
                            absent_employees=[dict(employee=e, asset_category='ADT', absence_type=t)for e,t in zip(employees,['Illness','AWOP','Leave'])])
    def tearDown(self):
        frappe.set_user('Administrator');frappe.db.rollback(save_point='absence_workflow')
    def test_submittable_schema(self):
        self.assertTrue(frappe.get_meta('Employee Absence').is_submittable)
        df=frappe.get_meta('Employee Absence Detail').get_field('leave_application_verified')
        self.assertTrue(df.read_only);self.assertTrue(df.allow_on_submit);self.assertEqual(str(df.default),'0')
    def doc(self):
        return frappe.get_doc(self.api.save_submission(self.payload))
    def test_submit_and_system_only_verification(self):
        from is_attendance.controllers.absenteeism import set_leave_verification
        doc=self.doc();doc.submit();self.assertEqual(doc.docstatus,1);self.assertTrue(doc.submitted_on)
        self.assertTrue(all(not r.leave_application_verified for r in doc.absent_employees))
        doc.absent_employees[-1].leave_application_verified=1
        with self.assertRaises(frappe.PermissionError):doc.save()
        updated=set_leave_verification(doc.name,doc.absent_employees[-1].name,True)
        self.assertTrue(updated.absent_employees[-1].leave_application_verified)
        updated.absent_employees[0].asset_category='Dozer'
        with self.assertRaises(frappe.PermissionError):updated.save()
    def test_operator_validation_and_zero(self):
        doc=self.doc();doc.operator_availability[0].operator_count=0;doc.save();doc.submit()
        self.assertEqual(doc.operator_availability[0].operator_count,0)
    def test_duplicate_negative_and_fractional_counts(self):
        import copy
        for kind in ['duplicate','negative','fraction']:
            data=copy.deepcopy(self.payload)
            if kind=='duplicate':data['operator_availability'][1]['asset_category']='ADT'
            else:data['operator_availability'][0]['operator_count']=-1 if kind=='negative' else 1.5
            with self.subTest(kind=kind),self.assertRaises(frappe.ValidationError):self.api.save_submission(data)
    def test_missing_categories_block_submit(self):
        self.payload['operator_availability']=self.payload['operator_availability'][:1]
        doc=self.doc()
        with self.assertRaises(frappe.ValidationError):doc.submit()
    def test_forged_verification_rejected(self):
        self.payload['absent_employees'][0]['leave_application_verified']=1
        with self.assertRaises(frappe.PermissionError):self.doc()
    def test_old_reasons_rejected_for_new_rows(self):
        self.payload['absent_employees'][0]['absence_type']='Sick Leave'
        with self.assertRaises(frappe.ValidationError):self.doc()
    def test_zero_absentees_and_night(self):
        self.payload.update(absent_employees=[],shift='Night')
        doc=self.doc();doc.submit();self.assertEqual(doc.total_absent,0);self.assertIn('-NIGHT-',doc.name)
    def test_control_clerk_and_management_permissions(self):
        from is_attendance.controllers.absenteeism import set_leave_verification
        for role in ['Control Clerk','Payroll Manager']:
            user='absence-'+role.lower().replace(' ','-')+'@example.invalid'
            frappe.get_doc(dict(doctype='User',email=user,first_name='Absence Test',send_welcome_email=0,roles=[dict(role=role)])).insert(ignore_permissions=True)
            frappe.get_doc(dict(doctype='IS Attendance User Branch',parent='IS Attendance Settings',parenttype='IS Attendance Settings',parentfield='hr_per_branch',user=user,branch='Koppie')).insert(ignore_permissions=True)
            frappe.clear_cache(user=user);frappe.set_user(user)
            self.assertEqual(bool(frappe.has_permission('Employee Absence','submit')),role=='Control Clerk')
            if role=='Control Clerk':
                doc=self.doc();doc.submit();self.assertEqual(doc.docstatus,1)
                with self.assertRaises(frappe.PermissionError):set_leave_verification(doc.name,doc.absent_employees[-1].name,True)
            else:
                self.assertTrue(self.api.generate_report('2098-12-20','2098-12-20')['reports'])
                with self.assertRaises(frappe.PermissionError):self.doc()
            with self.assertRaises(frappe.PermissionError):self.api.check_site('Bankfontein')
            frappe.set_user('Administrator');frappe.clear_cache(user=user)
    def test_history_and_legacy_edit_compatibility(self):
        before=[frappe.get_doc('Employee Absence',name).as_dict() for name in frappe.get_all('Employee Absence',filters={'legacy_absence_record':1},pluck='name')]
        if not before:self.skipTest('No migrated historical records on this LAB site')
        for saved in before:
            doc=frappe.get_doc('Employee Absence',saved['name'])
            self.assertEqual([(r.name,r.absence_type,r.remarks)for r in doc.absent_employees],[(r['name'],r['absence_type'],r.get('remarks'))for r in saved['absent_employees']])
            self.assertTrue(doc.legacy_absence_record)
            html=frappe.get_print('Employee Absence',doc.name,print_format='Employee Absence WhatsApp',doc=doc)
            self.assertIn('Not captured on this historical report.',html)
            for row in doc.absent_employees:self.assertIn(row.absence_type,html)
            reasons=[r.absence_type for r in doc.absent_employees]
            doc.save();self.assertEqual([r.absence_type for r in doc.absent_employees],reasons)
    def test_borrowed_child_reference_denied(self):
        first=self.doc()
        self.payload['shift']='Night'
        other=self.doc().as_dict()
        other['absent_employees'][0]['name']=first.absent_employees[0].name
        with self.assertRaises(frappe.PermissionError):self.api.save_submission(other)
    def test_verification_preserves_other_fields_and_stale_protection(self):
        from is_attendance.controllers.absenteeism import set_leave_verification
        doc=self.doc();doc.submit();before=doc.as_dict()
        updated=set_leave_verification(doc.name,doc.absent_employees[-1].name,True,expected_modified=doc.modified)
        self.assertEqual(updated.site,before.site);self.assertEqual(updated.submitted_on,before.submitted_on)
        self.assertEqual([r.operator_count for r in updated.operator_availability],[r.operator_count for r in before.operator_availability])
        with self.assertRaises(frappe.TimestampMismatchError):set_leave_verification(doc.name,doc.absent_employees[-1].name,False,expected_modified=before.modified)
    def test_direct_child_save_cannot_bypass_parent(self):
        from frappe.client import save
        user='absence-direct-child@example.invalid'
        frappe.get_doc(dict(doctype='User',email=user,first_name='Absence Test',send_welcome_email=0,roles=[dict(role='Control Clerk')])).insert(ignore_permissions=True)
        doc=self.doc();doc.submit()
        frappe.set_user(user)
        child=doc.absent_employees[-1].as_dict();child.leave_application_verified=1
        with self.assertRaises(frappe.PermissionError):save(frappe.as_json(child))
        frappe.set_user('Administrator');self.payload['shift']='Night';draft=self.doc()
        frappe.set_user(user)
        for row in [draft.absent_employees[0],draft.operator_availability[0]]:
            with self.subTest(child=row.doctype),self.assertRaises(frappe.PermissionError):save(frappe.as_json(row.as_dict()))
        frappe.set_user('Administrator');frappe.clear_cache(user=user)
    def test_standard_print_and_no_hr_side_effects(self):
        types=['Employee Checkin','Leave Application','Clocking Adjustment','Attendance','Salary Slip']
        before={dt:frappe.db.count(dt)for dt in types}
        doc=self.doc();doc.submit()
        html=frappe.get_print('Employee Absence',doc.name,print_format='Employee Absence WhatsApp',doc=doc)
        for value in ['ISAMBANE','Operator Availability','Total Absent','Illness','AWOP','Leave','Not verified',doc.name]:self.assertIn(value,html)
        self.assertEqual(before,{dt:frappe.db.count(dt)for dt in types})

if __name__=='__main__':
    os.chdir('/home/juan/juan-bench/sites');frappe.init(site='juan.isambane.co.za');frappe.connect()
    try:
        assert frappe.local.site=='juan.isambane.co.za'
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(EmployeeAbsenceLAB))
    finally:frappe.db.rollback();frappe.destroy()
    raise SystemExit(not result.wasSuccessful())
