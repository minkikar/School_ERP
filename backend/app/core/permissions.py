"""The permission catalogue, plan features and starting roles.

A permission is ``module.action``. A module may need a plan feature; without it every permission in the
module is switched off for that school, whatever the role says. Roles are copied into each school, where
administrators can change them.

``scope`` limits which students a role can reach: the whole school, or only assigned sections. Families
never hold staff permissions. They use the separate family API, which checks the child on every call.
"""

from dataclasses import dataclass, field

# module: (label, plan feature or None, {action: description})
MODULES: dict[str, tuple[str, str | None, dict[str, str]]] = {
    "school": ("School settings", None, {"read": "View settings", "write": "Change settings and branding"}),
    "users": ("Users", None, {"read": "View accounts", "write": "Invite and suspend accounts"}),
    "roles": ("Roles", None, {"read": "View roles", "write": "Create and change roles"}),
    "audit": ("Audit log", None, {"read": "View the audit log"}),
    "privacy": ("Privacy requests", None, {"read": "View consents and requests", "write": "Handle privacy requests"}),
    "academics": ("Academics", None, {"read": "View classes, subjects and calendar", "write": "Change academic setup",
                                      "plan": "Write lesson plans and syllabus progress"}),
    "students": ("Students", None, {"read": "View student records", "write": "Add and edit students",
                                    "sensitive": "View medical, category and disability details",
                                    "promote": "Promote, transfer and withdraw students"}),
    "admissions": ("Admissions", None, {"read": "View enquiries and applications", "write": "Work on applications",
                                        "approve": "Approve or reject applications"}),
    "attendance": ("Attendance", None, {"read": "View attendance", "mark": "Mark attendance",
                                        "approve": "Approve corrections and leave"}),
    "timetable": ("Timetable", None, {"read": "View timetables", "write": "Edit timetables",
                                      "publish": "Publish timetables"}),
    "fees": ("Fees", None, {"read": "View fees and dues", "configure": "Set up fee structures",
                            "collect": "Record payments", "refund": "Request refunds",
                            "approve": "Approve refunds and concessions"}),
    "finance": ("Expenses and reconciliation", None, {"read": "View expenses", "write": "Record expenses",
                                                      "approve": "Approve expenses"}),
    "exams": ("Examinations", None, {"read": "View examinations", "manage": "Create and schedule examinations",
                                     "marks": "Enter marks", "verify": "Review submitted marks",
                                     "publish": "Approve and publish results"}),
    "hr": ("Staff and HR", None, {"read": "View staff records", "write": "Edit staff records",
                                  "leave": "Approve staff leave", "attendance": "Mark staff attendance"}),
    "payroll": ("Payroll", "payroll", {"read": "View payroll", "process": "Set up and run payroll",
                                       "approve": "Approve payroll"}),
    "library": ("Library", "library", {"read": "View the library", "write": "Edit the catalogue",
                                       "circulate": "Issue and return books"}),
    "transport": ("Transport", "transport", {"read": "View transport", "write": "Manage transport"}),
    "inventory": ("Inventory", "inventory", {"read": "View stock and assets", "write": "Manage stock and orders",
                                             "approve": "Approve purchases"}),
    "hostel": ("Hostel", "hostel", {"read": "View the hostel", "write": "Manage the hostel"}),
    "canteen": ("Canteen", "canteen", {"read": "View the canteen", "write": "Manage the canteen"}),
    "front_office": ("Front office", None, {"read": "View visitors and calls", "write": "Manage the front desk"}),
    "events": ("Events", None, {"read": "View events", "write": "Manage events"}),
    "discipline": ("Discipline", None, {"read": "View incidents", "write": "Record incidents and actions"}),
    "counselling": ("Counselling", None, {"read": "View counselling notes", "write": "Write counselling notes"}),
    "communication": ("Circulars", None, {"read": "View circulars", "send": "Draft circulars",
                                          "approve": "Approve and publish circulars"}),
    "messages": ("Parent messages", None, {"use": "Message parents"}),
    "complaints": ("Complaints", None, {"read": "View complaints", "write": "Handle complaints"}),
    "documents": ("Documents", None, {"read": "View documents", "write": "Upload documents",
                                      "issue": "Issue certificates and ID cards"}),
    "lms": ("Learning", "lms", {"read": "View courses", "author": "Create courses and assessments",
                                "grade": "Grade work", "moderate": "Moderate discussions"}),
    "reports": ("Reports", None, {"read": "View reports", "export": "Export data"}),
    "subscription": ("Subscription", None, {"read": "View the plan", "write": "Change the plan"}),
    "support": ("Support", None, {"use": "Contact Satrika support"}),
}

FEATURES: dict[str, str] = {
    "lms": "Learning management and online exams", "payroll": "Payroll", "library": "Library",
    "transport": "Transport", "inventory": "Inventory and assets", "hostel": "Hostel", "canteen": "Canteen",
    "white_label": "School branding", "multi_campus": "More than one campus",
}

ALL_PERMISSIONS: frozenset[str] = frozenset(
    f"{module}.{action}" for module, (_, _, actions) in MODULES.items() for action in actions)

# Held back from administrators by default: counselling notes are confidential.
CONFIDENTIAL = frozenset({"counselling.read", "counselling.write"})


def _expand(*patterns: str) -> frozenset[str]:
    granted: set[str] = set()
    for pattern in patterns:
        module, _, action = pattern.partition(".")
        found = {p for p in ALL_PERMISSIONS if p.startswith(f"{module}.") and action in ("*", p.partition(".")[2])}
        if not found:
            raise ValueError(f"Unknown permission {pattern}")
        granted |= found
    return frozenset(granted)


@dataclass(frozen=True)
class RoleTemplate:
    code: str
    name: str
    portal: str
    permissions: frozenset[str] = field(default_factory=frozenset)
    scope: str = "school"
    description: str = ""


_STAFF = ("academics.read", "timetable.read", "events.read", "communication.read", "support.use")

ROLE_TEMPLATES: dict[str, RoleTemplate] = {t.code: t for t in (
    RoleTemplate("school_admin", "School administrator", "admin", ALL_PERMISSIONS - CONFIDENTIAL,
                 description="Runs the school's setup and daily administration"),
    RoleTemplate("principal", "Principal", "principal", _expand(
        *_STAFF, "academics.*", "students.*", "admissions.*", "attendance.*", "timetable.*", "fees.read", "fees.approve",
        "finance.read", "finance.approve", "exams.*", "hr.read", "hr.leave", "payroll.read", "payroll.approve",
        "discipline.*", "communication.*", "messages.use", "complaints.*", "documents.*", "lms.read", "reports.*",
        "events.*", "inventory.read", "inventory.approve", "library.read", "transport.read", "hostel.read", "school.read"),
        description="Academic oversight and approvals"),
    RoleTemplate("academic_coordinator", "Academic coordinator", "principal", _expand(
        *_STAFF, "academics.*", "students.read", "attendance.*", "timetable.*", "exams.read", "exams.verify",
        "lms.*", "reports.read", "communication.send")),
    RoleTemplate("teacher", "Teacher", "teacher", _expand(
        *_STAFF, "academics.plan", "students.read", "attendance.read", "attendance.mark", "exams.read", "exams.marks",
        "lms.*", "messages.use", "discipline.read", "discipline.write", "communication.send", "reports.read"),
        scope="assigned", description="Teaches assigned classes"),
    RoleTemplate("accountant", "Accountant", "accounts", _expand(
        *_STAFF, "students.read", "fees.read", "fees.configure", "fees.collect", "fees.refund", "finance.read",
        "finance.write", "reports.*")),
    RoleTemplate("hr_manager", "HR manager", "hr", _expand(
        *_STAFF, "hr.*", "payroll.read", "payroll.process", "documents.*", "reports.*")),
    RoleTemplate("exam_coordinator", "Examination coordinator", "exams", _expand(
        *_STAFF, "students.read", "exams.read", "exams.manage", "exams.marks", "exams.verify", "lms.read", "lms.author",
        "documents.read", "documents.issue", "reports.*")),
    RoleTemplate("librarian", "Librarian", "library", _expand(*_STAFF, "students.read", "library.*", "reports.read")),
    RoleTemplate("transport_manager", "Transport manager", "transport", _expand(
        *_STAFF, "students.read", "transport.*", "reports.read")),
    RoleTemplate("receptionist", "Receptionist", "front_office", _expand(
        *_STAFF, "students.read", "front_office.*", "admissions.read", "admissions.write", "complaints.*")),
    RoleTemplate("hostel_warden", "Hostel warden", "hostel", _expand(
        *_STAFF, "students.read", "hostel.*", "complaints.read", "complaints.write")),
    RoleTemplate("counsellor", "Counsellor", "counsellor", _expand(
        *_STAFF, "students.read", "students.sensitive", "counselling.*", "discipline.read", "messages.use")),
    RoleTemplate("inventory_manager", "Inventory manager", "inventory", _expand(
        *_STAFF, "inventory.read", "inventory.write", "canteen.*", "reports.read")),
    RoleTemplate("lab_assistant", "Lab assistant", "inventory", _expand(*_STAFF, "inventory.read", "inventory.write")),
    RoleTemplate("sports_coordinator", "Sports coordinator", "staff", _expand(*_STAFF, "students.read", "events.*")),
    RoleTemplate("security_staff", "Security staff", "front_office", _expand("front_office.*", "events.read", "support.use")),
    RoleTemplate("student", "Student", "student", scope="family"),
    RoleTemplate("parent", "Parent", "parent", scope="family"),
)}

PORTALS = tuple(dict.fromkeys(t.portal for t in ROLE_TEMPLATES.values()))
# When someone holds several roles, their home page follows the first match here.
PORTAL_PRIORITY = ("admin", "principal", "accounts", "hr", "exams", "library", "transport", "hostel", "counsellor",
                   "inventory", "front_office", "teacher", "staff", "parent", "student")


def allowed_by_plan(permissions: set[str], features: set[str]) -> set[str]:
    return {p for p in permissions
            if (needed := MODULES[p.partition(".")[0]][1]) is None or needed in features}
