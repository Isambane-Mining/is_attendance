"""Absenteeism capture/report APIs. No Attendance, Leave or payroll side effects."""
from collections import Counter
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime
from frappe.core.doctype.user_permission.user_permission import get_user_permissions

from is_attendance.isambane_attendance.doctype.employee_absence.permissions import allowed_sites, check_site

DOCTYPE = 'Employee Absence'
ABSENCE_TYPES = ('Illness', 'AWOP', 'Leave')
LEGACY_ABSENCE_TYPES = ('Sick Leave', 'Annual Leave', 'Absent Without Notice', 'Family Responsibility Leave', 'Other')
EQUIPMENT_CATEGORIES = ('ADT', 'Excavator', 'Dozer', 'Grader', 'Service Truck', 'Diesel Bowsers', 'Water Bowser', 'TLB', 'FEL')
CATEGORY_LABELS = {'Diesel Bowsers': 'Diesel Bowser', 'FEL': 'Front End Loader'}


def require_access(ptype='read'):
    if frappe.session.user == 'Guest' or not frappe.has_permission(DOCTYPE, ptype):
        frappe.throw(_('Not permitted to access Employee Absence.'), frappe.PermissionError)


@frappe.whitelist()
def capabilities():
    require_access()
    return {'can_capture': bool(frappe.has_permission(DOCTYPE, 'create')),
            'can_write': bool(frappe.has_permission(DOCTYPE, 'write'))}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def site_query(doctype, txt, searchfield, start, page_len, filters=None):
    require_access()
    conditions = {'name': ['like', '%' + txt + '%']}
    sites = allowed_sites()
    if sites is not None:
        conditions['name'] = ['in', [s for s in sites if txt.lower() in s.lower()]]
    return frappe.get_all('Branch', filters=conditions, fields=['name'], as_list=True,
                          start=start, page_length=min(page_len, 50), order_by='name')


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def employee_query(doctype, txt, searchfield, start, page_len, filters=None):
    require_access('create')
    # Supervisors need only identity fields, not access to HR Employee documents.
    conditions = employee_scope_filters()
    return frappe.get_all('Employee', filters=conditions,
                          or_filters={'name': ['like', '%' + txt + '%'], 'employee_name': ['like', '%' + txt + '%']},
                          fields=['name', 'employee_name', 'branch'], as_list=True,
                          start=start, page_length=min(page_len, 50), order_by='employee_name, name')


def employee_scope_filters():
    """The same identity scope is used by search, exact lookup and save validation."""
    conditions = {}
    sites = allowed_sites()
    if sites is not None:
        conditions['branch'] = ['in', sites]
    employee_limits = [p.doc for p in get_user_permissions().get('Employee', [])
                       if not p.applicable_for or p.applicable_for == DOCTYPE]
    if employee_limits:
        conditions['name'] = ['in', employee_limits]
    return conditions


def resolve_employee_identity(employee, missing_ok=False):
    """Internal limited resolver. Callers enforce document or capture permission first."""
    identity = frappe.db.get_value('Employee', employee, ['employee_name', 'branch', 'status'], as_dict=True) if employee else None
    if not identity:
        if missing_ok:
            return {'employee': employee or '', 'employee_name': '', 'status': 'Missing' if employee else ''}
        frappe.throw(_('Employee {0} does not exist.').format(employee))
    scope = employee_scope_filters()
    if ('branch' in scope and identity.branch not in scope['branch'][1]) or (
            'name' in scope and employee not in scope['name'][1]):
        frappe.throw(_('Employee {0} is outside your authorised scope.').format(employee), frappe.PermissionError)
    return dict(employee=employee, employee_name=identity.employee_name, status=identity.status)


def validate_multi_skilled(available, rows, absent_employees):
    try:
        count = Decimal(str(0 if available in (None, "") else available))
        if not count.is_finite() or count < 0 or count != count.to_integral_value():
            raise ValueError
    except (InvalidOperation, ValueError, TypeError):
        frappe.throw(_("Multi-skilled operators available must be a whole number zero or greater."))
    if len(rows) > count:
        frappe.throw(_("Multi-skilled allocations cannot exceed the number available."))
    seen = set(absent_employees)
    for row in rows:
        if not row.employee or row.allocated_to not in EQUIPMENT_CATEGORIES:
            frappe.throw(_("Select an Employee and an Asset Category for every multi-skilled allocation."))
        if row.employee in seen:
            frappe.throw(_("Employee {0} is already allocated or recorded as absent on this shift.").format(row.employee))
        row.employee_name = resolve_employee_identity(row.employee)["employee_name"]
        seen.add(row.employee)
    return int(count)


def operator_report_details(doc):
    allocations = doc.get("multi_skilled_allocations") or []
    counts = Counter(row.allocated_to for row in allocations)
    available = doc.get("multi_skilled_available") or 0
    unallocated = max(0, available - len(allocations))
    base = {row.asset_category: row.operator_count for row in doc.get("operator_availability") or []}
    availability = [
        dict(asset_category=CATEGORY_LABELS.get(category, category),
             operator_count=(base.get(category) or 0) + counts[category])
        for category in EQUIPMENT_CATEGORIES if category in base or counts[category]
    ]
    return dict(
        operator_availability=availability,
        multi_skilled_available=available,
        multi_skilled_unallocated=unallocated,
        multi_skilled_allocations=[
            dict(employee=row.employee, employee_name=row.employee_name,
                 allocated_to=CATEGORY_LABELS.get(row.allocated_to, row.allocated_to))
            for row in allocations
        ],
        total_operators_available=sum(row["operator_count"] for row in availability) + unallocated,
    )


@frappe.whitelist()
def get_employee_identity(employee):
    require_access('create')
    return resolve_employee_identity(employee, missing_ok=True)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def submission_query(doctype, txt, searchfield, start, page_len, filters=None):
    require_access()
    # get_list applies normal roles, User Permissions and the branch query hook.
    return frappe.get_list(DOCTYPE,
                           or_filters={key: ['like', '%' + txt + '%'] for key in ('name', 'site', 'date', 'shift')},
                           fields=['name', 'site', 'date', 'shift'], as_list=True,
                           start=start, page_length=min(page_len, 50), order_by='date desc, site, shift, name')


@frappe.whitelist()
def find_submission(site, date, shift):
    require_access()
    check_site(site)
    rows = frappe.get_list(DOCTYPE, filters={'site': site, 'date': getdate(date), 'shift': shift}, pluck='name', limit=1)
    return rows[0] if rows else None


@frappe.whitelist()
def load_submission(name):
    require_access()
    doc = frappe.get_doc(DOCTYPE, name)
    doc.check_permission('read')
    return doc.as_dict()


@frappe.whitelist(methods=['POST'])
def save_submission(data):
    data = frappe.parse_json(data)
    if not isinstance(data, dict):
        frappe.throw(_('Invalid submission.'))
    for field in ('site', 'date', 'shift'):
        if not data.get(field):
            frappe.throw(_('{0} is required.').format(field.replace('_', ' ').title()))
    name = data.get('name')
    if name:
        doc = frappe.get_doc(DOCTYPE, name)
        doc.check_permission('write')
        # Preserve the original timestamp: Document.save checks concurrent edits.
        if not data.get('modified'):
            frappe.throw(_('Reload the submission before saving.'))
        doc.modified = data['modified']
    else:
        require_access('create')
        doc = frappe.new_doc(DOCTYPE)
    for field in ('site', 'date', 'shift', 'supervisor', 'controller'):
        doc.set(field, data.get(field))
    if doc.docstatus != 0:
        frappe.throw(_('Submitted reports cannot be edited.'), frappe.PermissionError)
    if 'operator_availability' in data:
        doc.set('operator_availability', [])
        for row in data.get('operator_availability') or []:
            doc.append('operator_availability', {key: row.get(key) for key in ('name', 'asset_category', 'operator_count')})
    if 'multi_skilled_available' in data:
        doc.multi_skilled_available = data['multi_skilled_available']
    if 'multi_skilled_allocations' in data:
        doc.set('multi_skilled_allocations', [])
        for row in data.get('multi_skilled_allocations') or []:
            doc.append('multi_skilled_allocations', {key: row.get(key) for key in ('name', 'employee', 'allocated_to')})
    doc.set('absent_employees', [])
    for row in data.get('absent_employees') or []:
        doc.append('absent_employees', {key: row.get(key) for key in ('name', 'asset_category', 'employee', 'absence_type', 'remarks', 'leave_application_verified')})
    doc.save()
    return doc.as_dict()


@frappe.whitelist()
def generate_report(from_date, to_date, site=None, shift=None):
    require_access()
    if not from_date or not to_date:
        frappe.throw(_('From Date and To Date are required.'))
    start, end = getdate(from_date), getdate(to_date)
    if start > end:
        frappe.throw(_('From Date cannot be after To Date.'))
    if shift not in (None, '', 'All', 'Day', 'Night'):
        frappe.throw(_('Invalid shift.'))
    filters = {'date': ['between', [start, end]]}
    if site:
        check_site(site)
        filters['site'] = site
    if shift and shift != 'All':
        filters['shift'] = shift
    names = frappe.get_list(DOCTYPE, filters=filters, pluck='name', order_by='site, date, shift', limit_page_length=201)
    if len(names) > 200:
        frappe.throw(_('More than 200 submissions match. Narrow the site or date range.'))
    reports = []
    for name in names:
        doc = frappe.get_doc(DOCTYPE, name)
        doc.check_permission('read')
        reports.append({key: doc.get(key) for key in
                        ('name', 'site', 'date', 'shift', 'supervisor_name', 'controller_name', 'owner', 'docstatus', 'submitted_on', 'legacy_absence_record')})
        reports[-1].update(operator_report_details(doc))
        reports[-1].update(total_absent=len(doc.absent_employees),
                             captured_by=frappe.db.get_value('User', doc.owner, 'full_name') or doc.owner,
                             absent_employees=[{key: row.get(key) for key in ('employee', 'employee_name', 'asset_category', 'absence_type', 'leave_application_verified', 'remarks')}
                                               for row in doc.absent_employees])
    return {'reports': reports, 'generated_on': now_datetime(),
            'total_absent': sum(r['total_absent'] for r in reports)}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def category_query(doctype, txt, searchfield, start, page_len, filters=None):
    require_access('create')
    names = [c for c in EQUIPMENT_CATEGORIES if txt.lower() in (c + ' ' + CATEGORY_LABELS.get(c, c)).lower()]
    return [(c, CATEGORY_LABELS.get(c, c)) for c in names if frappe.db.exists('Asset Category', c)][start:start + min(page_len, 50)]


def set_leave_verification(name, row_name, verified, expected_modified=None):
    """Trusted future controller write path, deliberately not an HTTP endpoint.

    The caller must first find approved leave for the employee/date. This helper
    makes no leave decision and changes only the specified submitted child's bit.
    """
    if frappe.session.user != 'Administrator':
        frappe.throw(_('Only a trusted system process may verify leave.'), frappe.PermissionError)
    if verified not in (True, False, 0, 1):
        frappe.throw(_('Verification must be true or false.'))
    from is_attendance.isambane_attendance.doctype.employee_absence.employee_absence import verification_write
    doc = frappe.get_doc(DOCTYPE, name)
    if doc.docstatus != 1:
        frappe.throw(_('Only submitted reports can be verified.'))
    row = next((r for r in doc.absent_employees if r.name == row_name), None)
    if not row:
        frappe.throw(_('Employee row not found.'))
    if expected_modified:
        doc.modified = expected_modified
    row.leave_application_verified = int(verified)
    token = verification_write.set(True)
    try:
        doc.save()
    finally:
        verification_write.reset(token)
    return doc
