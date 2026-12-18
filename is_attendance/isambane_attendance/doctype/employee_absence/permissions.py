"""Record restrictions for Employee Absence; role grants live in its DocType JSON.

Frappe discovers list/document restrictions through hooks even for owned DocTypes.
Keep both entry points: validation alone cannot protect reads or standard lists.
See docs/employee_absence_architecture.md for the native-permission tradeoff.
"""
import frappe
from frappe import _
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from is_attendance.permissions import responsible_branches_for_user

DOCTYPE = 'Employee Absence'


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
    return '`tabEmployee Absence`.`site` in ({})'.format(','.join(frappe.db.escape(s) for s in sites))


def has_permission(doc, user=None, ptype=None):
    sites = allowed_sites(user)
    return sites is None or doc.site in sites
