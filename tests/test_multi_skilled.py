import unittest
from unittest.mock import patch

import frappe

from is_attendance.controllers import absenteeism as a


class TestMultiSkilled(unittest.TestCase):
    def test_report_counts_each_operator_once(self):
        doc = frappe._dict(multi_skilled_available=3, multi_skilled_allocations=[
            frappe._dict(employee='EMP-1', employee_name='Example Operator', allocated_to='Excavator'),
        ], operator_availability=[
            frappe._dict(asset_category='Excavator', operator_count=4),
            frappe._dict(asset_category='ADT', operator_count=7),
        ])
        payload = a.operator_report_details(doc)
        self.assertEqual({row['asset_category']: row['operator_count'] for row in payload['operator_availability']}, {'Excavator': 5, 'ADT': 7})
        self.assertEqual(payload['multi_skilled_unallocated'], 2)
        self.assertEqual(payload['total_operators_available'], 14)
        self.assertEqual(payload['multi_skilled_allocations'][0]['employee_name'], 'Example Operator')
        self.assertEqual(doc.operator_availability[0].operator_count, 4)

    def test_historical_submission_without_fields(self):
        payload = a.operator_report_details(frappe._dict(operator_availability=[]))
        self.assertEqual(payload['total_operators_available'], 0)
        self.assertEqual(payload['multi_skilled_allocations'], [])

    def test_allocation_validation(self):
        def row(employee='EMP-1', category='Excavator'):
            return frappe._dict(employee=employee, allocated_to=category)
        def check(count, rows, absent=()):
            return a.validate_multi_skilled(count, rows, absent)
        with patch.object(a, 'resolve_employee_identity', return_value={'employee_name':'Example Operator'}):
            valid = row()
            check(3, [valid])
            self.assertEqual(valid.employee_name, 'Example Operator')
            for count, rows, absent in [
                (-1, [], ()), ('1.5', [], ()), (0, [row()], ()),
                (2, [row(), row()], ()), (1, [row(category='Unknown')], ()),
                (1, [row()], ('EMP-1',)), (1, [row(employee='')], ()),
            ]:
                with self.subTest(count=count, rows=rows, absent=absent), self.assertRaises(frappe.ValidationError):
                    check(count, rows, absent)
