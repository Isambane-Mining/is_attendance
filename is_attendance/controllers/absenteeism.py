"""Absenteeism capture/report APIs. No Attendance, Leave or payroll side effects."""
import frappe
from frappe import _
from frappe.utils import getdate, now_datetime
from frappe.core.doctype.user_permission.user_permission import get_user_permissions

from is_attendance.permissions import responsible_branches_for_user

DOCTYPE = 'Employee Absenteeism'
ABSENCE_TYPES = ('Sick Leave', 'Annual Leave', 'Absent Without Notice', 'Family Responsibility Leave', 'Other')


def require_access(ptype='read'):
    if frappe.session.user == 'Guest' or not frappe.has_permission(DOCTYPE, ptype):
        frappe.throw(_('Not permitted to access Employee Absenteeism.'), frappe.PermissionError)


def allowed_sites(user=None):
    user = user or frappe.session.user
    if user == 'Administrator':
        return None
    limits = responsible_branches_for_user(user)
    permitted = [p.doc for p in get_user_permissions(user).get('Branch', [])
                 if not p.applicable_for or p.applicable_for == DOCTYPE]
    if limits and permitted:
        return sorted(set(limits) & set(permitted))
    return limits or permitted or None


def check_site(site, user=None):
    sites = allowed_sites(user)
    if sites is not None and site not in sites:
        frappe.throw(_('You do not have access to this site.'), frappe.PermissionError)


def permission_query(user=None):
    sites = allowed_sites(user)
    if sites is None:
        return ''
    if not sites:
        return '1=0'
    return '`tabEmployee Absenteeism`.`site` in ({})'.format(','.join(frappe.db.escape(s) for s in sites))


def has_permission(doc, user=None, ptype=None):
    sites = allowed_sites(user)
    return sites is None or doc.site in sites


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
    for field in ('site', 'date', 'shift', 'supervisor', 'controller'):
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
    doc.set('absent_employees', [])
    for row in data.get('absent_employees') or []:
        doc.append('absent_employees', {key: row.get(key) for key in ('employee', 'absence_type', 'remarks')})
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
                        ('name', 'site', 'date', 'shift', 'supervisor_name', 'controller_name', 'owner')})
        reports[-1].update(total_absent=len(doc.absent_employees),
                             captured_by=frappe.db.get_value('User', doc.owner, 'full_name') or doc.owner,
                             absent_employees=[{key: row.get(key) for key in ('employee', 'employee_name', 'absence_type', 'remarks')}
                                               for row in doc.absent_employees])
    return {'reports': reports, 'generated_on': now_datetime(),
            'total_absent': sum(r['total_absent'] for r in reports)}
