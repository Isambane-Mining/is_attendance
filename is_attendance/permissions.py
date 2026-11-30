# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""
Branch-scoped visibility for clocking data.

An HR User responsible for a specific Branch (e.g. the HR clerk at
Bankfontein) should only see clocking records for employees whose home
Branch (Employee.branch) is one they're responsible for. Responsibility is
configured on the ``IS Attendance Settings`` singleton's ``hr_per_branch``
child table (``IS Attendance User Branch``: user + branch rows).

This mirrors ir/permissions.py's Branch Limits design exactly (same
"no rows -> unrestricted" fallback, same SQL-subquery shape) rather than
inventing a new approach - see hr_per_branch there for the original.
"""

from __future__ import annotations

import frappe

SETTINGS_DOCTYPE = "IS Attendance Settings"

# Doctype -> fieldname holding the Employee link whose Employee.branch is
# checked against a user's hr_per_branch rows.
BRANCH_LIMITED_DOCTYPES = {
    "Employee Checkin": "employee",
    "Clocking Adjustment": "employee",
}


def responsible_branches_for_user(user: str | None = None) -> list[str]:
    """Branches `user` is responsible for, from IS Attendance Settings.hr_per_branch.
    An empty list means the branch limit doesn't apply to this user at all -
    callers must treat that as "no restriction", not "restricted from everything"."""
    user = user or frappe.session.user
    rows = frappe.get_all(
        "IS Attendance User Branch",
        filters={
            "parent": SETTINGS_DOCTYPE,
            "parenttype": SETTINGS_DOCTYPE,
            "parentfield": "hr_per_branch",
            "user": user,
        },
        fields=["branch"],
    )
    return [row.branch for row in rows if row.get("branch")]


def _employee_branch(employee: str | None) -> str | None:
    if not employee:
        return None
    return frappe.db.get_value("Employee", employee, "branch")


def _branch_is_restricted(employee: str | None, user: str | None = None) -> bool:
    """True only if this user has hr_per_branch rows (branch limits apply to them
    at all) AND the employee's branch isn't among them. No rows -> unrestricted."""
    branches = responsible_branches_for_user(user)
    if not branches:
        return False
    return _employee_branch(employee) not in branches


def _sql_branch_condition(doctype: str, employee_field: str, user: str | None) -> str | None:
    branches = responsible_branches_for_user(user)
    if not branches:
        return None
    escaped = ", ".join(frappe.db.escape(value) for value in branches)
    return (
        f"`tab{doctype}`.`{employee_field}` IN "
        f"(SELECT name FROM `tabEmployee` WHERE branch IN ({escaped}))"
    )


def _permission_query(doctype: str, user: str | None) -> str:
    employee_field = BRANCH_LIMITED_DOCTYPES.get(doctype)
    if not employee_field:
        return ""
    return _sql_branch_condition(doctype, employee_field, user) or ""


def _has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    user = user or frappe.session.user
    employee_field = BRANCH_LIMITED_DOCTYPES.get(doc.doctype)
    if not employee_field:
        return True
    if _branch_is_restricted(doc.get(employee_field), user):
        return False
    return True


def employee_checkin_permission_query_conditions(user: str | None = None) -> str:
    return _permission_query("Employee Checkin", user)


def employee_checkin_has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    return _has_permission(doc, user, ptype)


def clocking_adjustment_permission_query_conditions(user: str | None = None) -> str:
    return _permission_query("Clocking Adjustment", user)


def clocking_adjustment_has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    return _has_permission(doc, user, ptype)


# ---------------------------------------------------------------------------
# Payroll records (HRMS Salary Slip / Salary Structure Assignment / Salary Structure)
#
# HRMS grants the Employee role read on these and relies on per-user Employee
# User Permissions to narrow it; a user without one sees every record, and an
# Employee User Permission would also restrict every other Employee-linked
# doctype. Instead this is a fail-closed, payroll-only rule:
#   - HR Manager (and Administrator): every record, per their role permissions.
#   - Everyone else: only submitted records of an Employee linked to their user,
#     read/print only. A user with no linked Employee sees nothing.
# These hooks can only narrow what role permissions allow; they never grant.
# ---------------------------------------------------------------------------

PAYROLL_FULL_ACCESS_ROLES = {"HR Manager"}
PAYROLL_OWN_RECORD_PTYPES = {"read", "print"}

# Picking a record in a Link field is "select", not "read": link searches return only the
# record name, so they are left to role permissions and never narrowed here.
LINK_SEARCH_METHODS = {"frappe.desk.search.search_link", "frappe.desk.search.search_widget"}


def _in_link_search() -> bool:
    return (getattr(frappe.local, "form_dict", None) or {}).get("cmd") in LINK_SEARCH_METHODS


def _payroll_full_access(user: str) -> bool:
    return user == "Administrator" or bool(PAYROLL_FULL_ACCESS_ROLES & set(frappe.get_roles(user)))


def _payroll_permission_query(doctype: str, user: str | None) -> str:
    user = user or frappe.session.user
    if _payroll_full_access(user) or _in_link_search():
        return ""
    return (
        f"(`tab{doctype}`.`docstatus` = 1 AND `tab{doctype}`.`employee` IN "
        f"(SELECT name FROM `tabEmployee` WHERE user_id = {frappe.db.escape(user)}))"
    )


def _payroll_has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    user = user or frappe.session.user
    if _payroll_full_access(user) or ptype == "select":
        return True
    if (ptype or "read") not in PAYROLL_OWN_RECORD_PTYPES or doc.docstatus != 1 or not doc.get("employee"):
        return False
    return frappe.db.get_value("Employee", doc.employee, "user_id") == user


def salary_slip_permission_query_conditions(user: str | None = None) -> str:
    return _payroll_permission_query("Salary Slip", user)


def salary_slip_has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    return _payroll_has_permission(doc, user, ptype)


def salary_structure_assignment_permission_query_conditions(user: str | None = None) -> str:
    return _payroll_permission_query("Salary Structure Assignment", user)


def salary_structure_assignment_has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    return _payroll_has_permission(doc, user, ptype)


# Salary Structure has no employee field: a non-HR-Manager user may only see a structure
# that one of their own submitted Salary Structure Assignments points to (read/print only).
def _own_structures_sql(user: str) -> str:
    return (
        "SELECT ssa.salary_structure FROM `tabSalary Structure Assignment` ssa "
        "JOIN `tabEmployee` emp ON emp.name = ssa.employee "
        f"WHERE ssa.docstatus = 1 AND emp.user_id = {frappe.db.escape(user)}"
    )


def salary_structure_permission_query_conditions(user: str | None = None) -> str:
    user = user or frappe.session.user
    if _payroll_full_access(user) or _in_link_search():
        return ""
    return f"(`tabSalary Structure`.`docstatus` = 1 AND `tabSalary Structure`.`name` IN ({_own_structures_sql(user)}))"


def salary_structure_has_permission(doc, user: str | None = None, ptype: str | None = None) -> bool:
    user = user or frappe.session.user
    if _payroll_full_access(user) or ptype == "select":
        return True
    if (ptype or "read") not in PAYROLL_OWN_RECORD_PTYPES or doc.docstatus != 1:
        return False
    return bool(frappe.db.sql(f"{_own_structures_sql(user)} AND ssa.salary_structure = %s LIMIT 1", doc.name))
