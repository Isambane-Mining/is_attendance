"""LAB-only concurrent first/existing-series naming test; removes its own fixtures."""
import os
from concurrent.futures import ThreadPoolExecutor

import frappe

SITE = 'juan.isambane.co.za'
DATE = '2098-12-15'
PREFIX = 'ABS-' + DATE + '-DAY-'
os.chdir('/home/juan/juan-bench/sites')
frappe.init(site=SITE)
frappe.connect()
frappe.set_user('Administrator')
assert not frappe.db.exists('Series', PREFIX), 'Reserved test series already exists; inspect before running'
assert not frappe.db.exists('Employee Absence', {'date': DATE}), 'Reserved test date contains records'
employees = frappe.get_all('Employee', filters={'branch': 'Koppie'}, pluck='name', limit=2)
frappe.db.rollback()
frappe.destroy()


def submit(site):
    frappe.init(site=SITE)
    frappe.connect()
    frappe.set_user('Administrator')
    try:
        from is_attendance.controllers.absenteeism import save_submission
        saved = save_submission(dict(site=site, date=DATE, shift='Day', supervisor=employees[0],
                                     controller=employees[1], absent_employees=[dict(employee=employees[0], asset_category='ADT', absence_type='Leave')]))
        frappe.db.commit()
        return saved['name']
    finally:
        frappe.db.rollback()
        frappe.destroy()


try:
    names, errors = [], []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in [pool.submit(submit, site) for site in ('Koppie', 'Bankfontein', 'MIW')]:
            try:
                names.append(result.result(timeout=60))
            except Exception as error:
                errors.append(error)
    assert not errors, repr(errors)
    assert len(set(names)) == 3
    assert sorted(int(name.rsplit('-', 1)[1]) for name in names) == [1, 2, 3]
    print('PASS LAB concurrent first-series creation: three sites, one date/shift, unique sequential references 00001–00003.')
finally:
    frappe.init(site=SITE)
    frappe.connect()
    frappe.set_user('Administrator')
    try:
        for name in frappe.get_all('Employee Absence', filters={'date': DATE, 'site': ['in', ['Koppie','Bankfontein','MIW']], 'owner': 'Administrator'}, pluck='name'):
            frappe.delete_doc('Employee Absence', name)
        frappe.db.delete('Series', {'name': PREFIX})
        frappe.db.commit()
    finally:
        frappe.destroy()
