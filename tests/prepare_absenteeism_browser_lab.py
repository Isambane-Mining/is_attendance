"""Temporary LAB browser users/sessions. Run with --cleanup after browser tests."""
import json
import os
import sys

import frappe
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

AUTH_FILE = '/tmp/absenteeism-lab-auth.json'
USERS = {'supervisor': ('absenteeism-browser-capture@example.invalid', 'Production Supervisor'),
         'management': ('absenteeism-browser-view@example.invalid', 'Payroll Manager'),
         'control': ('absenteeism-browser-control@example.invalid', 'Control Clerk')}
os.chdir('/home/juan/juan-bench/sites')
frappe.init(site='juan.isambane.co.za')
frappe.connect()
frappe.set_user('Administrator')
try:
    assert frappe.local.site == 'juan.isambane.co.za'
    if '--cleanup' in sys.argv:
        if os.path.exists(AUTH_FILE):
            fixture = json.load(open(AUTH_FILE)).get('fixture_name')
            if fixture and frappe.db.exists('Employee Absence', fixture):
                frappe.delete_doc('Employee Absence', fixture)
        for user, _ in USERS.values():
            frappe.db.delete('IS Attendance User Branch', {'user': user})
            if frappe.db.exists('User', user):
                frappe.delete_doc('User', user, ignore_permissions=True)
        if os.path.exists(AUTH_FILE):
            data = json.load(open(AUTH_FILE))
            from frappe.sessions import delete_session
            for sid in [data[key] for key in data if key == 'sid' or key.endswith('_sid')]:
                delete_session(sid)
            os.unlink(AUTH_FILE)
        frappe.db.commit()
        print('Temporary LAB browser users, branch assignments and sessions removed.')
    else:
        for user, role in USERS.values():
            if frappe.db.exists('User', user):
                raise RuntimeError('Browser fixture user exists: run --cleanup before preparing again')
            frappe.get_doc(dict(doctype='User', email=user, first_name='Absenteeism Browser Test',
                                send_welcome_email=0, user_type='System User',
                                roles=[dict(role=role)])).insert(ignore_permissions=True)
            frappe.get_doc(dict(doctype='IS Attendance User Branch', parent='IS Attendance Settings',
                                parenttype='IS Attendance Settings', parentfield='hr_per_branch',
                                user=user, branch='Koppie')).insert(ignore_permissions=True)
        frappe.local.request = Request(EnvironBuilder(path='/').get_environ())
        frappe.local.request_ip = '127.0.0.1'
        from frappe.sessions import Session
        data = {'sid': Session('Administrator', resume=False).sid}
        for label, (user, _) in USERS.items():
            data[label + '_sid'] = Session(user, resume=False).sid
        from is_attendance.controllers.absenteeism import save_submission
        frappe.set_user('Administrator')
        employees = frappe.get_all('Employee', filters={'branch':'Koppie'}, pluck='name', limit=2)
        fixture = save_submission(dict(site='Koppie',date='2098-12-03',shift='Day',supervisor=employees[0],controller=employees[1],absent_employees=[dict(employee=employees[0],asset_category='ADT', absence_type='Leave',remarks='Temporary browser fixture')]))
        data['fixture_name'] = fixture['name']
        fd = os.open(AUTH_FILE, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f)
        frappe.db.commit()
        print('Private LAB browser fixture sessions prepared.')
finally:
    frappe.destroy()
