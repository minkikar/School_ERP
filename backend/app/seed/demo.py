"""Two complete fictional schools, a few sample accounts for the platform console, and one sign-in per role.

History is written directly. Anything with rules behind it (fees, results, payroll, loans) goes through the
same services the application uses, so balances and percentages are real calculations.
"""

import calendar
import random
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from multiprocessing import get_context
from typing import Any

from sqlalchemy import create_engine, delete, select, text, update

from app.core import cache
from app.core.config import settings
from app.core.context import Ctx
from app.core.db import forget_connections, platform_session, tenant_session
from app.core.permissions import ALL_PERMISSIONS, FEATURES
from app.core.security import check_password_strength, hash_password
from app.models import metadata
from app.modules.academics import models as a
from app.modules.academics.service import apply_board, working_days
from app.modules.admissions.models import Application, ApplicationEvent, Enquiry
from app.modules.attendance.models import AttendanceRecord, AttendanceSession, StaffAttendance, StudentLeave
from app.modules.canteen.models import CanteenItem, CanteenMenu, CanteenSale, MealPlan, MealSubscription
from app.modules.communication import announcements
from app.modules.communication.models import Announcement, Complaint, ComplaintUpdate, Conversation, MeetingDay, MeetingSlot, Message, Notification
from app.modules.events.models import Achievement, EventRegistration, SchoolEvent
from app.modules.exams import service as exams
from app.modules.exams.models import CoScholasticGrade, Exam, ExamPaper, MarkEntry, PaperSection
from app.modules.fees import service as fees
from app.modules.fees.models import ConcessionType, Expense, ExpenseCategory, FeeHead, FeeInstalment, FeeInvoice, FeeStructure, FeeStructureItem, StudentConcession
from app.modules.front_office.models import Appointment, CallLog, GatePass, Parcel, Visitor
from app.modules.hostel.models import Hostel, HostelAllocation, HostelBed, HostelLeave, HostelRoom, MessMenu
from app.modules.hr import service as hr
from app.modules.hr.models import LeaveRequest, LeaveType, SalaryComponent, SalaryLine, SalaryStructure
from app.modules.identity import service as identity
from app.modules.identity.models import ConsentRecord, User
from app.modules.inventory.models import Asset, Item, ItemCategory, PurchaseRequest, Supplier
from app.modules.inventory.router import move_stock
from app.modules.library import service as library
from app.modules.library.models import Book, BookCategory, BookCopy, Loan
from app.modules.lms import assignments, courses, quizzes
from app.modules.lms.models import Assignment, CourseUnit, Discussion, DiscussionPost, Lesson, LessonProgress, Question, QuestionBank, Quiz, Submission
from app.modules.onboarding.router import add_defaults, create_classes
from app.modules.people.models import Department, Designation, Employee, EmploymentEvent, Enrolment, Guardian, Student, StudentGuardian
from app.modules.platform.models import Lead, Plan, SaasInvoice, SaasPayment, Subscription, SupportTicket, TicketMessage, UsageSnapshot
from app.modules.seed_marker import DEMO_DOMAINS
from app.modules.tenancy.models import NumberSequence, Tenant
from app.modules.timetable import service as timetable
from app.modules.timetable.models import Timetable
from app.modules.transport.models import Driver, Route, RouteStop, TransportAllocation, Vehicle, VehicleDocument, VehicleService
from app.modules.welfare.models import CounsellingSession, DisciplinaryAction, Incident
from app.seed import content as c

TODAY = date.today()
START = date(TODAY.year if TODAY.month >= 4 else TODAY.year - 1, 4, 1)
END = date(START.year + 1, 3, 31)
NOW = datetime.now(UTC)


def at(day: date, hour: int = 10, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), UTC) - timedelta(hours=5, minutes=30)


class Builder:
    def __init__(self, tenant_id: uuid.UUID, roles: dict[str, uuid.UUID], domain: str, password_hash: str, seed: int) -> None:
        self.id, self.roles, self.domain, self.hash = tenant_id, roles, domain, password_hash
        self.dice = random.Random(seed)
        self.used: set[str] = set()
        self.phone = 10_000 * seed

    def name(self, gender: str, surname: str | None = None) -> str:
        for _ in range(200):
            name = f"{self.dice.choice(c.GIRLS if gender == 'female' else c.BOYS)} {surname or self.dice.choice(c.SURNAMES)}"
            if name not in self.used:
                self.used.add(name)
                return name
        return name

    def number(self) -> str:
        """Indian mobile numbers start with 6 to 9, so numbers starting with 5 reach nobody."""
        self.phone += 1
        return f"+91 5{self.phone // 100_000:04d} {self.phone % 100_000:05d}"

    def account(self, db: Any, name: str, role: str, email: str | None = None, username: str | None = None) -> uuid.UUID:
        user = User(full_name=name, email=email, username=username, password_hash=self.hash, email_verified_at=NOW)
        db.add(user)
        db.flush()
        identity.add_membership(db, self.id, user.id, [self.roles[role]])
        return user.id

    def ctx(self, user_id: uuid.UUID, name: str, employee_id: uuid.UUID | None = None) -> Ctx:
        return Ctx(user_id=user_id, session_id=user_id, name=name, tenant_id=self.id, portal="admin", scope="school", permissions=set(ALL_PERMISSIONS), features=set(FEATURES), employee_id=employee_id)


STAFF = [("school_admin", "admin", "Office", "Office assistant"), ("principal", "principal", "Leadership", "Principal"), ("teacher", "teacher", "Science", "Senior teacher"), ("accountant", "accounts", "Office", "Accountant"), ("hr_manager", "hr", "Office", "Office assistant"),
         ("exam_coordinator", "exams", "Leadership", "Vice principal"), ("librarian", "library", "Library", "Librarian"), ("transport_manager", "transport", "Transport", "Office assistant"), ("receptionist", "reception", "Office", "Office assistant"),
         ("hostel_warden", "hostel", "Hostel", "Office assistant"), ("counsellor", "counsellor", "Student care", "Office assistant"), ("inventory_manager", "stores", "Office", "Office assistant")]
SUBJECT_TEAMS = {"Languages": ["ENG", "HIN", "SAN"], "Mathematics": ["MAT"], "Science": ["SCI", "EVS", "PHY", "CHE", "BIO"], "Humanities": ["SST"], "Arts and sport": ["ART", "PED"], "Computing": ["COM", "CSC"]}


def base(b: Builder, db: Any, board: str, levels: tuple[int, int], sections: list[str], teachers_per_team: dict[str, int]) -> dict[str, Any]:
    year = a.AcademicYear(name=f"{START.year}-{str(END.year)[2:]}", starts_on=START, ends_on=END, is_current=True)
    db.add_all([year, a.AcademicYear(name=f"{END.year}-{str(END.year + 1)[2:]}", starts_on=date(END.year, 4, 1), ends_on=date(END.year + 1, 3, 31))])
    db.flush()
    create_classes(db, *levels, sections, 36, True)
    apply_board(db, board)
    add_defaults(db)
    db.add(NumberSequence(key="admission", prefix=f"A{START:%y}-", digits=4, next_value=1))
    for title, kind, start, end in (("Independence Day", "holiday", date(START.year, 8, 15), None), ("Autumn break", "vacation", date(START.year, 10, 19), date(START.year, 10, 24)), ("Gandhi Jayanti", "holiday", date(START.year, 10, 2), None),
                                    ("Christmas", "holiday", date(START.year, 12, 25), None), ("Winter break", "vacation", date(START.year, 12, 28), date(END.year, 1, 2)), ("Republic Day", "holiday", date(END.year, 1, 26), None),
                                    ("Science exhibition", "event", date(END.year, 1, 16), None), ("Annual examinations", "exam", date(END.year, 2, 22), date(END.year, 3, 12))):
        # The school is open on the day the demo is made, or there would be no register to try.
        if kind in ("holiday", "vacation") and start <= TODAY <= (end or start):
            continue
        db.add(a.CalendarEvent(academic_year_id=year.id, title=title, kind=kind, starts_on=start, ends_on=end or start))
    departments = {n: Department(name=n) for n in (*SUBJECT_TEAMS, "Leadership", "Office", "Library", "Transport", "Hostel", "Student care")}
    db.add_all(departments.values())
    db.flush()
    jobs = {d.name: d.id for d in db.scalars(select(Designation))}

    def hire(name: str, gender: str, team: str, job: str, teaching: bool, user_id: uuid.UUID | None = None) -> Employee:
        joined = START - timedelta(days=b.dice.randint(120, 3600))
        person = Employee(employee_no=f"E-{len(staff) + 1:04d}", full_name=name, gender=gender, date_of_birth=date(b.dice.randint(1968, 1998), b.dice.randint(1, 12), b.dice.randint(1, 28)), phone=b.number(), email=None, address=f"{b.dice.randint(1, 90)} {b.dice.choice(c.STREETS)}",
                          department_id=departments[team].id, designation_id=jobs[job], is_teaching=teaching, joined_on=joined, qualification=("M.Sc., B.Ed." if team in ("Science", "Mathematics", "Computing") else b.dice.choice(["M.A., B.Ed.", "B.A., B.Ed."])) if teaching else "",
                          employment_type=b.dice.choices(["permanent", "probation", "contract", "part_time"], [80, 8, 8, 4])[0], experience_years=Decimal(b.dice.randint(1, 22)),
                          bank_name="Sample Bank", bank_last4=f"{b.dice.randint(0, 9999):04d}", user_id=user_id, max_periods_per_week=32)
        db.add(person)
        db.add(EmploymentEvent(employee_id=person.id, kind="joined", happened_on=joined, details="Joined the school"))
        staff.append(person)
        return person

    staff: list[Employee] = []
    people: dict[str, Employee] = {}
    with platform_session(b.id) as pdb:
        accounts = {}
        for role, short, _, _ in STAFF:
            gender = b.dice.choice(["female", "male"])
            name = b.name(gender)
            accounts[role] = (name, gender, b.account(pdb, name, role, email=f"{short}@{b.domain}"))
        for n in (2, 3):
            gender = b.dice.choice(["female", "male"])
            name = b.name(gender)
            accounts[f"teacher{n}"] = (name, gender, b.account(pdb, name, "teacher", email=f"teacher{n}@{b.domain}"))
    for role, _, team, job in STAFF:
        name, gender, user = accounts[role]
        people[role] = hire(name, gender, team, job, role == "teacher", user)
    for role, team in (("teacher2", "Mathematics"), ("teacher3", "Languages")):
        name, gender, user = accounts[role]
        people[role] = hire(name, gender, team, "Teacher", True, user)
    teams: dict[str, list[Employee]] = {t: [] for t in SUBJECT_TEAMS}
    teams["Science"].append(people["teacher"])
    teams["Mathematics"].append(people["teacher2"])
    teams["Languages"].append(people["teacher3"])
    for team, count in teachers_per_team.items():
        while len(teams[team]) < count:
            gender = b.dice.choice(["female", "female", "male"])
            teams[team].append(hire(b.name(gender), gender, team, "Teacher", True))
    db.flush()
    departments["Leadership"].head_id = people["principal"].id
    departments["Science"].head_id = people["teacher"].id
    return {"year": year, "people": people, "teams": teams, "staff": staff}


def assign_teachers(b: Builder, db: Any, world: dict[str, Any], home: tuple[int, str]) -> None:
    """Shares subjects out by load. The demo teacher gets the home section and its science."""
    year, teams = world["year"], world["teams"]
    load: dict[uuid.UUID, int] = {}
    rows = db.execute(select(a.Section, a.SchoolClass, a.ClassSubject, a.Subject.code).join(a.SchoolClass, a.SchoolClass.id == a.Section.class_id).join(a.ClassSubject, a.ClassSubject.class_id == a.SchoolClass.id).join(a.Subject, a.Subject.id == a.ClassSubject.subject_id)
                      .order_by(a.SchoolClass.level.desc(), a.Section.position, a.ClassSubject.position)).all()
    by_section: dict[uuid.UUID, list[uuid.UUID]] = {}
    for section, klass, link, code in rows:
        team = teams[next(t for t, codes in SUBJECT_TEAMS.items() if code in codes)]
        own = {"SCI": world["people"]["teacher"], "MAT": world["people"]["teacher2"], "ENG": world["people"]["teacher3"]}.get(code)
        person = own if (klass.level, section.name) == home and own else min(team, key=lambda e: (load.get(e.id, 0), e.employee_no))
        load[person.id] = load.get(person.id, 0) + link.periods_per_week
        db.add(a.TeachingAssignment(academic_year_id=year.id, section_id=section.id, subject_id=link.subject_id, employee_id=person.id))
        by_section.setdefault(section.id, []).append(person.id)
    taken = {world["people"]["teacher"].id}
    for section, klass in db.execute(select(a.Section, a.SchoolClass).join(a.SchoolClass, a.SchoolClass.id == a.Section.class_id).order_by(a.SchoolClass.level.desc(), a.Section.position)):
        if (klass.level, section.name) == home:
            section.class_teacher_id = world["people"]["teacher"].id
            continue
        choice = next((e for e in by_section[section.id] if e not in taken), None)
        section.class_teacher_id = choice
        if choice:
            taken.add(choice)
    db.flush()


def enrol_students(b: Builder, db: Any, world: dict[str, Any], per_section: tuple[int, int]) -> list[Student]:
    year, students, families = world["year"], [], []
    streams = db.execute(select(a.Section, a.SchoolClass.level).join(a.SchoolClass, a.SchoolClass.id == a.Section.class_id).order_by(a.SchoolClass.level, a.Section.position)).all()
    count = 0
    for section, level in streams:
        group = []
        for _ in range(b.dice.randint(*per_section)):
            count += 1
            gender = b.dice.choice(["female", "male"])
            # About one child in six has an older brother or sister here.
            family = b.dice.choice(families) if families and b.dice.random() < 0.17 else None
            surname = family[0] if family else b.dice.choice(c.SURNAMES)
            born = date(START.year - 5 - max(level, 1), b.dice.randint(1, 12), b.dice.randint(1, 28))
            joined = START - timedelta(days=365 * b.dice.randint(0, max(0, min(level - 1, 6)))) + timedelta(days=b.dice.randint(0, 20))
            student = Student(admission_no=f"A{joined:%y}-{count:04d}", full_name=b.name(gender, surname), gender=gender, date_of_birth=born, admitted_on=joined, blood_group=b.dice.choice(["A+", "B+", "O+", "AB+", "O-", "B-"]), address=f"{b.dice.randint(1, 90)} {b.dice.choice(c.STREETS)}",
                              city=world["city"][0], state=world["city"][1], pincode=world["city"][2], mother_tongue=b.dice.choice(["Tamil", "Hindi", "Kannada", "Malayalam", "English"]), house=b.dice.choice(["Banyan", "Neem", "Gulmohar", "Peepal"]),
                              pen=f"{b.dice.randint(10**10, 10**11 - 1)}" if b.dice.random() < 0.8 else None, social_category=b.dice.choice(["general", "obc", "sc", "general", None]))
            group.append((student, family, surname))
        group.sort(key=lambda g: g[0].full_name)
        for roll, (student, family, surname) in enumerate(group, 1):
            db.add(student)
            students.append(student)
            if family is None:
                parents = []
                for relation in ("mother", "father") if b.dice.random() < 0.75 else (b.dice.choice(["mother", "father"]),):
                    parent = Guardian(full_name=b.name("female" if relation == "mother" else "male", surname), phone=b.number(), occupation=b.dice.choice(c.OCCUPATIONS), address=student.address)
                    db.add(parent)
                    parents.append((parent, relation))
                family = (surname, parents)
                families.append(family)
            student.address = family[1][0][0].address
            world.setdefault("links", []).append((student, section, level, roll, family[1]))
    db.flush()
    for student, section, _, roll, parents in world["links"]:
        db.add(Enrolment(academic_year_id=year.id, student_id=student.id, class_id=section.class_id, section_id=section.id, roll_no=roll, started_on=max(START, student.admitted_on)))
        for n, (parent, relation) in enumerate(parents):
            db.add(StudentGuardian(student_id=student.id, guardian_id=parent.id, relation=relation, is_primary=n == 0))
        db.add(ConsentRecord(student_id=student.id, guardian_id=parents[0][0].id, purpose="admission_and_education", given=True, method="signed_form", recorded_on=at(max(START, student.admitted_on))))
    db.execute(update(NumberSequence).where(NumberSequence.key == "admission").values(next_value=count + 1, prefix="A{yy}-"))
    db.flush()
    return students


def record_attendance(b: Builder, db: Any, world: dict[str, Any], days_back: int, skip_today: uuid.UUID | None) -> None:
    year = world["year"]
    days = [d for d in working_days(db, year, max(START, TODAY - timedelta(days=days_back)), TODAY)]
    rosters: dict[uuid.UUID, list[Student]] = {}
    for student, section, *_ in world["links"]:
        rosters.setdefault(section.id, []).append(student)
    # A few children miss school far more often than the rest, so the shortage report has something to find.
    habit = {s.id: (0.30 if b.dice.random() < 0.03 else b.dice.choice([0.02, 0.03, 0.05, 0.07])) for s, *_ in world["links"]}
    for day in days:
        cold = 1.7 if day.month in (12, 1) else 1.0
        for section_id, roster in rosters.items():
            if day == TODAY and (section_id == skip_today or b.dice.random() < 0.3):
                continue
            session = AttendanceSession(academic_year_id=year.id, section_id=section_id, date=day, marked_at=at(day, 8, 40))
            db.add(session)
            world.setdefault("marks", []).extend((session.id, s.id, day, "absent" if (r := b.dice.random()) < habit[s.id] * cold else "late" if r > 0.985 else "leave" if r > 0.975 else "half_day" if r > 0.971 else "present") for s in roster)
    db.flush()
    db.add_all(AttendanceRecord(session_id=i, student_id=s, date=d, status=m) for i, s, d, m in world.pop("marks"))
    for day in days[-45:]:
        for person in world["staff"]:
            if person.joined_on <= day:
                roll = b.dice.random()
                db.add(StaffAttendance(employee_id=person.id, date=day, status="absent" if roll < 0.02 else "half_day" if roll < 0.028 else "late" if roll < 0.055 else "present", check_in=time(8, b.dice.randint(0, 25)), check_out=time(15, b.dice.randint(10, 59))))
    db.flush()


def set_up_fees(b: Builder, db: Any, world: dict[str, Any], ctx: Ctx, bands: list[tuple[str, int, int, int]]) -> None:
    year = world["year"]
    heads = {h.code: h for h in db.scalars(select(FeeHead))}
    classes = {k.level: k.id for k in db.scalars(select(a.SchoolClass))}
    kinds = [ConcessionType(name="Brother or sister here", kind="sibling", method="percent", percent=10, head_ids=[str(heads["TUI"].id)]), ConcessionType(name="Merit scholarship", kind="scholarship", method="percent", percent=50, head_ids=[str(heads["TUI"].id)]),
             ConcessionType(name="RTE admission", kind="rte", method="percent", percent=100), ConcessionType(name="Child of staff", kind="staff_child", method="percent", percent=25)]
    db.add_all(kinds)
    db.flush()
    for student, *_ in world["links"]:
        if (roll := b.dice.random()) < 0.09:
            db.add(StudentConcession(academic_year_id=year.id, student_id=student.id, concession_type_id=kinds[0 if roll < 0.05 else 1 if roll < 0.065 else 2 if roll < 0.08 else 3].id, reason="Approved at admission", status="approved", decided_at=at(START)))
    db.flush()
    quarters = [("April to June", date(START.year, 4, 15)), ("July to September", date(START.year, 7, 10)), ("October to December", date(START.year, 10, 12)), ("January to March", date(END.year, 1, 11))]
    for name, low, high, tuition in bands:
        structure = FeeStructure(academic_year_id=year.id, name=name, class_ids=[str(classes[n]) for n in range(low, high + 1) if n in classes], status="active")
        db.add(structure)
        db.flush()
        for position, (label, due) in enumerate(quarters):
            instalment = FeeInstalment(structure_id=structure.id, name=label, due_on=due, position=position)
            db.add(instalment)
            db.flush()
            db.add(FeeStructureItem(instalment_id=instalment.id, head_id=heads["TUI"].id, amount_paise=tuition * 100))
            if position == 0:
                db.add(FeeStructureItem(instalment_id=instalment.id, head_id=heads["ACT"].id, amount_paise=250_000))
            if position in (1, 3):
                db.add(FeeStructureItem(instalment_id=instalment.id, head_id=heads["EXM"].id, amount_paise=80_000))
            if high > 10:
                db.add(FeeStructureItem(instalment_id=instalment.id, head_id=heads["LAB"].id, amount_paise=150_000))
        db.flush()
        for instalment in list(db.scalars(select(FeeInstalment).where(FeeInstalment.structure_id == structure.id).order_by(FeeInstalment.position))):
            fees.issue_invoices(db, ctx, structure, None, {instalment.id}, on=min(TODAY, max(START, instalment.due_on - timedelta(days=21))))
    owed: dict[uuid.UUID, list[FeeInvoice]] = {}
    for invoice in db.scalars(select(FeeInvoice).where(FeeInvoice.due_on <= TODAY + timedelta(days=30), FeeInvoice.status == "open", FeeInvoice.total_paise > 0).order_by(FeeInvoice.due_on)):
        owed.setdefault(invoice.student_id, []).append(invoice)
    plan: list[tuple[date, uuid.UUID, list[FeeInvoice]]] = []
    for student_id, invoices in owed.items():
        if b.dice.random() < 0.38:
            # These families settle the half-year in one go, on the first due date.
            plan.append((invoices[0].due_on, student_id, invoices[:2]))
            invoices = invoices[2:]
        for invoice in invoices:
            age = (TODAY - invoice.due_on).days
            chance = 0.985 if age > 200 else 0.95 if age > 120 else 0.83 if age > 0 else 0.05
            if b.dice.random() < chance:
                paid_on = min(TODAY, invoice.due_on + timedelta(days=int(b.dice.triangular(-14, 75, 2)))) if age > 0 else TODAY - timedelta(days=b.dice.randint(0, 2))
                plan.append((max(START, paid_on), student_id, [invoice]))
    for paid_on, student_id, invoices in sorted(plan, key=lambda p: (p[0], p[2][0].number)):
        mode = b.dice.choices(["upi", "bank_transfer", "cash", "cheque", "card"], [46, 22, 18, 8, 6])[0]
        amount = sum(i.total_paise for i in invoices)
        part = amount if b.dice.random() > 0.04 else amount // 200 * 100
        if part:
            fees.collect(db, ctx, student_id=student_id, amount=part, mode=mode, reference="" if mode == "cash" else f"{mode[:3].upper()}{b.dice.randint(10**8, 10**9 - 1)}", received_on=paid_on, invoice_ids=[i.id for i in invoices])
    categories = {e.name: e.id for e in db.scalars(select(ExpenseCategory))}
    for n in range(26):
        name, payee, low, high = b.dice.choice([("Electricity and water", "Hill Power Supply", 28_000, 46_000), ("Repairs and maintenance", "Blue Ridge Repairs", 4_000, 32_000), ("Stationery", "Paper House", 3_000, 18_000), ("Fuel", "Valley Fuels", 22_000, 41_000), ("Events", "Stage and Sound", 8_000, 26_000)])
        db.add(Expense(spent_on=TODAY - timedelta(days=n * 9 + b.dice.randint(0, 6)), category_id=categories[name], payee=payee, amount_paise=b.dice.randint(low, high) * 100, mode="bank_transfer", reference=f"NEFT{b.dice.randint(10**7, 10**8)}", status="pending" if n < 2 else "approved", recorded_by=ctx.user_id))
    db.flush()


def hold_exams(b: Builder, db: Any, world: dict[str, Any], ctx: Ctx, levels: range) -> None:
    year = world["year"]
    ability = {s.id: min(0.98, max(0.24, b.dice.gauss(0.66, 0.15))) for s, *_ in world["links"]}
    classes = {k.level: k.id for k in db.scalars(select(a.SchoolClass))}
    rosters: dict[uuid.UUID, list[Student]] = {}
    for student, section, *_ in world["links"]:
        rosters.setdefault(section.id, []).append(student)
    teacher = {(t.section_id, t.subject_id): t.employee_id for t in db.scalars(select(a.TeachingAssignment))}
    sections = {k: [s.id for s in db.scalars(select(a.Section).where(a.Section.class_id == k))] for k in classes.values()}

    def make(name: str, kind: str, weight: int, first: date, single: Decimal | None) -> tuple[Exam, list[ExamPaper]]:
        exam = Exam(academic_year_id=year.id, name=name, kind=kind, weight=weight, instructions="Reach the hall 15 minutes early. Bring your ID card and your own pens.")
        db.add(exam)
        db.flush()
        papers = []
        for level in levels:
            if level not in classes:
                continue
            exams.add_class(db, exam, classes[level], single)
            day = first
            for paper in db.scalars(select(ExamPaper).where(ExamPaper.exam_id == exam.id, ExamPaper.class_id == classes[level]).order_by(ExamPaper.created_at, ExamPaper.id)):
                while day.weekday() == 6:
                    day += timedelta(days=1)
                paper.date, paper.starts_at, paper.minutes = day, time(9, 0), 60 if single else 180
                day += timedelta(days=2)
                papers.append(paper)
        exam.starts_on, exam.ends_on = min(p.date for p in papers), max(p.date for p in papers)
        db.flush()
        return exam, papers

    def fill(papers: list[ExamPaper], state: str, share: float = 1.0) -> None:
        for paper in papers:
            for section_id in sections[paper.class_id]:
                evaluator = teacher.get((section_id, paper.subject_id))
                mine = evaluator in {world["people"][p].id for p in ("teacher", "teacher2", "teacher3")}
                done = b.dice.random() < share and not (share < 1 and mine)
                db.add(PaperSection(paper_id=paper.id, section_id=section_id, evaluator_id=evaluator, status=(b.dice.choice(["submitted", "verified", "verified"]) if share < 1 else state) if done else b.dice.choice(["pending", "in_progress"]), submitted_at=NOW if done else None))
                if not done:
                    continue
                for student in rosters.get(section_id, []):
                    level = min(1.0, max(0.05, b.dice.gauss(ability[student.id], 0.09)))
                    absent = b.dice.random() < 0.012
                    marks = {} if absent else {p["code"]: str(min(Decimal(str(p["max"])), (Decimal(str(p["max"])) * Decimal(str(level if p["code"] in ("TH", "OB") else min(1.0, level + 0.15)))).quantize(Decimal("0.5")))) for p in paper.components}
                    db.add(MarkEntry(paper_id=paper.id, student_id=student.id, section_id=section_id, marks=marks, total=Decimal(0) if absent else sum(Decimal(v) for v in marks.values()), state="absent" if absent else "scored"))
        db.flush()

    for name, kind, weight, first, single in (("Periodic test 1", "periodic", 10, date(START.year, 7, 13), Decimal(40)), ("Half-yearly examination", "term", 30, date(START.year, 9, 14), None)):
        exam, papers = make(name, kind, weight, first, single)
        fill(papers, "verified")
        exams.compute(db, exam)
        exam.status, exam.published_at, exam.approved_by = "published", at(exam.ends_on + timedelta(days=12)), ctx.user_id  # type: ignore[operator]
    exam, papers = make("Periodic test 2", "periodic", 10, date(START.year, 12, 7), Decimal(40))
    fill(papers, "verified", share=0.55)
    exam.status = "marks_entry"
    exam, _ = make("Annual examination", "annual", 50, date(END.year, 2, 22), None)
    exam.status = "scheduled"
    rules = {k.id: k for k in db.scalars(select(a.AcademicPolicy))}
    for student, section, level, *_ in world["links"]:
        if level in levels:
            policy = rules[db.get_one(a.SchoolClass, section.class_id).policy_id]
            for area in policy.rules["co_scholastic"]["areas"][:3]:
                db.add(CoScholasticGrade(academic_year_id=year.id, student_id=student.id, area=area, grade=b.dice.choice(policy.rules["co_scholastic"]["grades"][:3])))
    db.flush()


def teach(b: Builder, db: Any, world: dict[str, Any], ctx: Ctx, section: a.Section, student: Student) -> None:
    """A science course with lessons, homework, a graded assignment and an online test."""
    subject = {s.code: s.id for s in db.scalars(select(a.Subject))}
    teacher, roster = world["people"]["teacher"], [s for s, sec, *_ in world["links"] if sec.id == section.id]
    course = courses.create_course(db, ctx, {"title": "Science, Class 10 A", "summary": "Light and electricity, with experiments you can try at home.", "category": "subject", "subject_id": subject["SCI"], "class_id": section.class_id, "teacher_id": teacher.id, "audience": "section", "section_ids": [section.id]})
    lessons: list[Lesson] = []
    for position, (title, rows) in enumerate(c.SCIENCE):
        unit = CourseUnit(course_id=course.id, title=title, position=position)
        db.add(unit)
        db.flush()
        for name, body in rows:
            lesson = Lesson(course_id=course.id, unit_id=unit.id, title=name, body=body, position=len(lessons), minutes=b.dice.choice([10, 15, 20]), prerequisite_id=lessons[-1].id if lessons else None)
            db.add(lesson)
            db.flush()
            lessons.append(lesson)
    course.status = "published"
    for pupil in roster:
        reach = 2 if pupil.id == student.id else b.dice.randint(0, len(lessons))
        db.add_all(LessonProgress(lesson_id=x.id, student_id=pupil.id, opened_at=NOW - timedelta(days=20 - n), completed_at=NOW - timedelta(days=20 - n)) for n, x in enumerate(lessons[:reach]))
    for title, code, person in (("Mathematics, Class 10 A", "MAT", "teacher2"), ("English, Class 10 A", "ENG", "teacher3")):
        other = courses.create_course(db, ctx, {"title": title, "summary": "", "category": "subject", "subject_id": subject[code], "class_id": section.class_id, "teacher_id": world["people"][person].id, "audience": "section", "section_ids": [section.id]})
        unit = CourseUnit(course_id=other.id, title="Getting started", position=0)
        db.add(unit)
        db.flush()
        db.add(Lesson(course_id=other.id, unit_id=unit.id, title="What we will study this term", body="Read the plan for the term and note one topic you already know well and one you find difficult."))
        other.status = "published"
    old = Assignment(academic_year_id=world["year"].id, kind="assignment", course_id=course.id, subject_id=subject["SCI"], teacher_id=teacher.id, title="Ray diagrams", instructions="Draw ray diagrams for three objects placed at different distances from a plane mirror. Label every angle.", max_marks=10, due_at=NOW - timedelta(days=6), status="published", published_at=NOW - timedelta(days=14))
    new = Assignment(academic_year_id=world["year"].id, kind="project", course_id=course.id, subject_id=subject["SCI"], teacher_id=teacher.id, title="Build a simple circuit", instructions="Use a cell, a bulb and wire to build a working circuit. Take a photograph, and explain what happens when you add a second bulb.", max_marks=20, due_at=NOW + timedelta(days=5), status="published", published_at=NOW - timedelta(days=2))
    home = Assignment(academic_year_id=world["year"].id, kind="homework", section_ids=[str(section.id)], subject_id=subject["ENG"], teacher_id=world["people"]["teacher3"].id, title="Read chapter 6 and write five questions", max_marks=5, due_at=NOW + timedelta(days=2), status="published", published_at=NOW - timedelta(days=1))
    db.add_all([old, new, home])
    db.flush()
    item = assignments.gradebook.item_for(db, course.id, "assignment", old.id, old.title, old.max_marks)
    for n, pupil in enumerate(roster):
        if b.dice.random() < 0.16 and pupil.id != student.id:
            continue
        graded = pupil.id == student.id or n % 3
        marks = Decimal(b.dice.randint(5, 10)) if graded else None
        db.add(Submission(assignment_id=old.id, student_id=pupil.id, body="I placed the object at 10 cm, 20 cm and 30 cm. The image was always the same distance behind the mirror.", status="graded" if graded else "submitted", submitted_at=NOW - timedelta(days=7), marks=marks,
                          feedback="Clear diagrams. Label the normal next time." if graded else "", graded_at=NOW - timedelta(days=3) if graded else None))
        if graded:
            assignments.gradebook.set_grade(db, item, pupil.id, marks)
    bank = QuestionBank(name="Class 10 Science: light and electricity", subject_id=subject["SCI"], class_id=section.class_id)
    db.add(bank)
    db.flush()
    questions = []
    for kind, prompt, choices, answer, marks, difficulty, topic, why in c.QUESTIONS:
        options = {"choices": [{"id": i, "text": t} for i, t in zip(c.FOUR, choices, strict=True)]} if choices else {"pairs": [{"left": x, "right": y} for x, y in answer]} if kind == "matching" else {}
        given = {"correct": list(answer)} if choices else {"value": answer} if kind == "true_false" else {"accepted": answer} if kind in ("fill_blank", "short") else {"model": answer} if kind == "long" else {}
        stored = quizzes.check_question(kind, options, given)
        question = Question(bank_id=bank.id, kind=kind, prompt=prompt, options=stored[0], answer=stored[1], marks=marks, difficulty=difficulty, topic=topic, explanation=why)
        db.add(question)
        questions.append(question)
    db.flush()
    done = Quiz(course_id=course.id, title="Light: quick check", kind="quiz", minutes=15, attempts_allowed=2, shuffle_options=True, status="draft")
    live = Quiz(course_id=course.id, title="Light and electricity: online examination", kind="online_exam", minutes=30, opens_at=NOW - timedelta(days=1), closes_at=NOW + timedelta(days=10), negative_percent=25, shuffle_questions=True, shuffle_options=True, results="after_close",
                instructions="Answers are saved as you go. A wrong choice loses a quarter of the marks. The last question is read by your teacher.", status="draft")
    db.add_all([done, live])
    db.flush()
    quizzes.set_questions(db, done, [{"question_id": q.id} for q in questions[:6]])
    quizzes.set_questions(db, live, [{"question_id": q.id} for q in questions])
    for quiz in (done, live):
        quizzes.publish(db, ctx, quiz)
    for pupil in roster:
        if pupil.id == student.id or b.dice.random() < 0.25:
            continue
        attempt = quizzes.start(db, pupil.id, done.id)
        for q in questions[:6]:
            right = b.dice.random() < 0.72
            if q.kind in ("single", "multiple"):
                ids = [x["id"] for x in q.options["choices"]]
                picked = q.answer["correct"] if right else [b.dice.choice(ids)]
                quizzes.save_answer(db, pupil.id, attempt.id, q.id, {"choice": picked[0]} if q.kind == "single" else {"choices": picked})
            else:
                quizzes.save_answer(db, pupil.id, attempt.id, q.id, {"value": q.answer["value"] if right else not q.answer["value"]})
        quizzes.finish(db, attempt)
    ask = Discussion(course_id=course.id, kind="doubt", title="Why does a pencil look bent in water?", body="I put a pencil in a glass and it looked broken at the surface. Is that refraction too?", author_name=roster[1].full_name, last_post_at=NOW - timedelta(hours=20))
    talk = Discussion(course_id=course.id, kind="discussion", title="Share a photo of light in nature", body="Rainbows, shadows, reflections. What did you notice?", author_name=teacher.full_name, author_is_staff=True, replies=1, last_post_at=NOW - timedelta(days=2))
    db.add_all([ask, talk])
    db.flush()
    db.add(DiscussionPost(discussion_id=talk.id, author_name=roster[2].full_name, body="The lake near our house was a perfect mirror this morning."))
    units = [a.SyllabusUnit(class_subject_id=link, title=t, term=term, position=n, planned_periods=p) for link in db.scalars(select(a.ClassSubject.id).where(a.ClassSubject.class_id == section.class_id, a.ClassSubject.subject_id == subject["SCI"]))
             for n, (t, term, p) in enumerate((("Chemical reactions", "Term 1", 14), ("Life processes", "Term 1", 16), ("Light", "Term 2", 14), ("Electricity", "Term 2", 12), ("Our environment", "Term 2", 8)))]
    db.add_all(units)
    db.flush()
    db.add_all(a.SyllabusProgress(academic_year_id=world["year"].id, section_id=section.id, unit_id=u.id, status="completed" if n < 2 else "in_progress", completed_on=TODAY - timedelta(days=90 - 30 * n) if n < 2 else None) for n, u in enumerate(units[:3]))
    db.add(a.LessonPlan(academic_year_id=world["year"].id, employee_id=teacher.id, section_id=section.id, subject_id=subject["SCI"], week_start=TODAY - timedelta(days=TODAY.weekday()), title="Ohm's law: measure and plot", objectives="Students measure V and I for a wire and find R from the graph.", activities="Group experiment, then a class graph.", status="submitted"))
    db.flush()


def departments(b: Builder, db: Any, world: dict[str, Any], ctx: Ctx) -> None:
    dice, year, students = b.dice, world["year"], [s for s, *_ in world["links"]]
    seniors = [(s, level) for s, _, level, *_ in world["links"] if level >= 6]
    categories = {n: BookCategory(name=n) for n in sorted({k for *_, k in c.BOOKS})}
    db.add_all(categories.values())
    db.flush()
    copies, number = [], 0
    for title, author, kind in c.BOOKS:
        book = Book(title=title, author=author, category_id=categories[kind].id, shelf=f"{kind[0]}{dice.randint(1, 6)}", language="Hindi" if kind == "Hindi" else "English")
        db.add(book)
        db.flush()
        for _ in range(dice.randint(2, 5)):
            number += 1
            copies.append(BookCopy(book_id=book.id, accession_no=f"L-{number:05d}", price_paise=dice.randint(200, 900) * 100, acquired_on=START - timedelta(days=400)))
    db.add_all(copies)
    db.add(NumberSequence(key="accession", prefix="L-", digits=5, next_value=number + 1))
    db.flush()
    child = world["child"]
    others = [s for s in students if s is not child]
    readers = [child, *dice.sample(others, 59)]
    for copy, reader in zip(dice.sample(copies, 58), readers, strict=False):
        issued = TODAY - timedelta(days=9 if reader is child else dice.randint(1, 60))
        back = issued + timedelta(days=dice.randint(5, 19)) if (TODAY - issued).days > 22 and dice.random() < 0.9 else None
        db.add(Loan(copy_id=copy.id, student_id=reader.id, issued_on=issued, due_on=issued + timedelta(days=14), returned_on=back, fine_paise=library.fine_for({"fine_per_day_paise": 200}, issued + timedelta(days=14), back) if back else 0, fine_paid=True))
        copy.status = "available" if back else "issued"

    drivers = [Driver(full_name=b.name("male"), phone=b.number(), licence_no=f"DL-{n:06d}", licence_expires_on=TODAY + timedelta(days=dice.randint(-5, 700)), police_verified_on=START - timedelta(days=60)) for n in range(5)]
    helpers = [Driver(full_name=b.name("female"), phone=b.number(), role="attendant") for _ in range(4)]
    db.add_all(drivers + helpers)
    riders = [child, *dice.sample(others, 95)]
    for n in range(4):
        bus = Vehicle(registration_no=f"TN 43 DEMO {n + 1}", name=f"Bus {n + 1}", seats=[40, 32, 26, 40][n], model="Sample 32-seater", gps_device_id=f"demo-{n + 1}")
        db.add(bus)
        db.flush()
        route = Route(name=["Upper Coonoor", "Wellington", "Kotagiri Road", "Ketti Valley"][n], vehicle_id=bus.id, driver_id=drivers[n].id, attendant_id=helpers[n].id)
        db.add(route)
        db.flush()
        stops = [RouteStop(route_id=route.id, name=name, position=i, pickup_at=time(7, 5 + 8 * i), drop_at=time(15, 20 + 8 * i), monthly_fee_paise=(900 + 200 * i) * 100) for i, name in enumerate(c.STOPS[n * 3:n * 3 + 4])]
        db.add_all(stops)
        db.flush()
        db.add_all(TransportAllocation(academic_year_id=year.id, student_id=s.id, route_id=route.id, stop_id=dice.choice(stops).id, starts_on=START) for s in riders[n * 24:n * 24 + 24])
        db.add_all([VehicleDocument(vehicle_id=bus.id, kind="insurance", number=f"POL-{n}", expires_on=TODAY + timedelta(days=[12, 160, 240, -3][n])), VehicleDocument(vehicle_id=bus.id, kind="fitness", expires_on=TODAY + timedelta(days=200 + n)),
                    VehicleService(vehicle_id=bus.id, serviced_on=TODAY - timedelta(days=60), kind="routine", odometer_km=42_000 + n * 900, cost_paise=850_000, details="Oil, filters and brakes", next_due_on=TODAY + timedelta(days=30))])
    fees_head = fees.head_for(db, "transport", "Transport")
    first = TODAY.replace(day=1)
    for student_id, amount in db.execute(select(TransportAllocation.student_id, RouteStop.monthly_fee_paise).join(RouteStop, RouteStop.id == TransportAllocation.stop_id)).all():
        invoice = fees.charge(db, ctx, student_id, fees_head, f"Transport, {first:%B %Y}", amount, first + timedelta(days=9), on=first)
        if invoice and invoice.total_paise and dice.random() < 0.7:
            fees.collect(db, ctx, student_id=student_id, amount=invoice.total_paise, mode="upi", reference=f"UPI{dice.randint(10**8, 10**9)}", received_on=first + timedelta(days=dice.randint(0, max(0, TODAY.day - 1))), invoice_ids=[invoice.id])

    for name, kind, gender in (("Kurinji House", "girls", "female"), ("Shola House", "boys", "male")):
        hostel = Hostel(name=name, kind=kind, warden_id=world["people"]["hostel_warden"].id, monthly_fee_paise=950_000)
        db.add(hostel)
        db.flush()
        beds = []
        for floor in (0, 1):
            for n in range(1, 5):
                room = HostelRoom(hostel_id=hostel.id, name=f"{floor}{n:02d}", floor=floor)
                db.add(room)
                db.flush()
                beds += [HostelBed(room_id=room.id, name=f"Bed {i}") for i in (1, 2, 3)]
        db.add_all(beds)
        db.flush()
        residents = dice.sample([s for s, _ in seniors if s.gender == gender and s is not child], 17)
        db.add_all(HostelAllocation(student_id=s.id, bed_id=bed.id, started_on=START) for s, bed in zip(residents, beds, strict=False))
        db.add(HostelLeave(student_id=residents[0].id, leaves_at=at(TODAY + timedelta(days=2), 15), returns_at=at(TODAY + timedelta(days=5), 17), destination="Home, Coimbatore", escort="Father"))
        db.add_all(MessMenu(hostel_id=hostel.id, weekday=d, meal=m, items=i) for d in range(7) for m, i in (("breakfast", dice.choice(["Idli, sambar", "Poha, banana", "Upma, chutney"])), ("dinner", dice.choice(["Chapati, dal, salad", "Vegetable pulao, raita", "Rice, rasam, beans"]))))

    stock = {n: ItemCategory(name=n) for n in ("Stationery", "Laboratory", "Facilities", "Computers", "Classroom", "Music", "Sports")}
    db.add_all(stock.values())
    supplier = Supplier(name="Paper House", contact_person=b.name("male"), phone=b.number(), address="Market Street")
    db.add_all([supplier, Supplier(name="Lab and Learn", contact_person=b.name("female"), phone=b.number())])
    db.flush()
    items = []
    for code, name, unit, have, reorder in c.ITEMS:
        item = Item(code=code, name=name, unit=unit, reorder_level=reorder, category_id=stock["Laboratory" if code in ("BEA", "TTB") else "Sports" if code in ("FOO", "SHU") else "Facilities" if code in ("FIR", "SAN", "BUL") else "Stationery"].id)
        db.add(item)
        db.flush()
        move_stock(db, ctx, item.id, "received", Decimal(have + 12), note="Opening stock")
        move_stock(db, ctx, item.id, "issued", Decimal(12), issued_to="Classrooms")
        items.append(item)
    db.add(PurchaseRequest(number="PR26-0001", item_id=items[3].id, quantity=20, reason="Running low before the pre-boards", requested_by=ctx.user_id))
    db.add(NumberSequence(key="purchase_request", prefix="PR{yy}-", digits=4, next_value=2))
    for n in range(18):
        name, kind = c.ASSETS[n % len(c.ASSETS)]
        db.add(Asset(tag=f"AST-{n + 1:04d}", name=name, category_id=stock[kind].id, serial_no=f"SN{dice.randint(10**6, 10**7)}", purchased_on=START - timedelta(days=dice.randint(60, 1500)), cost_paise=dice.randint(4, 90) * 100_000, status="under_repair" if n == 5 else "in_use"))

    snacks = [CanteenItem(name=n, kind=k, price_paise=p * 100, allergens=g) for n, k, p, g in (("Vegetable sandwich", "snack", 30, "Wheat, milk"), ("Idli plate", "meal", 35, ""), ("Lemon rice", "meal", 40, "Mustard"), ("Fruit bowl", "snack", 30, ""), ("Buttermilk", "drink", 15, "Milk"), ("Masala dosa", "meal", 45, ""))]
    lunch = MealPlan(name="Hot lunch", description="A vegetarian lunch on every school day", monthly_paise=180_000)
    db.add_all([*snacks, lunch])
    db.add_all(CanteenMenu(weekday=d, meal="lunch", items=i) for d, i in enumerate(["Lemon rice, beans", "Chapati, chana, salad", "Vegetable biryani, raita", "Sambar rice, potato", "Pulao, dal", "Curd rice, pickle"]))
    db.flush()
    for s in dice.sample(students, 30):
        db.add(CanteenSale(student_id=s.id, kind="top_up", amount_paise=50_000, paid_by="balance", sold_on=TODAY - timedelta(days=20)))
        for _ in range(dice.randint(2, 7)):
            snack = dice.choice(snacks)
            db.add(CanteenSale(student_id=s.id, item_id=snack.id, kind="purchase", amount_paise=-snack.price_paise, paid_by="balance", sold_on=TODAY - timedelta(days=dice.randint(0, 18))))
    db.add_all(MealSubscription(student_id=s.id, plan_id=lunch.id, starts_on=START) for s in dice.sample(students, 40))
    db.flush()


def daily_life(b: Builder, db: Any, world: dict[str, Any], ctx: Ctx, child: Student, parent: Guardian) -> None:
    dice, year, students, people = b.dice, world["year"], [s for s, *_ in world["links"]], world["people"]
    classes = {k.level: k for k in db.scalars(select(a.SchoolClass))}
    for n in range(24):
        gender = dice.choice(["female", "male"])
        surname = dice.choice(c.SURNAMES)
        db.add(Enquiry(child_name=b.name(gender, surname), class_id=classes[dice.choice([1, 1, 1, 6, 9, 11])].id, guardian_name=b.name("female", surname), phone=b.number(), source=dice.choice(["walk_in", "website", "phone", "referral", "social_media"]), stage=dice.choice(["new", "new", "contacted", "visited", "lost"]),
                       assigned_to=people["receptionist"].id, follow_up_on=TODAY + timedelta(days=dice.randint(-3, 12)), created_at=NOW - timedelta(days=n * 3)))
    states = ["submitted"] * 4 + ["under_review"] * 4 + ["documents_pending"] * 2 + ["assessment"] * 3 + ["approved"] * 3 + ["waitlisted", "rejected"]
    for n, state in enumerate(states, 1):
        gender, surname, level = dice.choice(["female", "male"]), dice.choice(c.SURNAMES), dice.choice([1, 2, 6, 9])
        row = Application(number=f"APP{TODAY:%y}-{n:04d}", academic_year_id=year.id, class_id=classes[level].id, child_name=b.name(gender, surname), gender=gender, date_of_birth=date(START.year - 5 - level, dice.randint(1, 12), dice.randint(1, 28)), guardian_name=b.name("female", surname), phone=b.number(),
                          address=f"{dice.randint(1, 90)} {dice.choice(c.STREETS)}", city="Coonoor", status=state, fee_paise=50_000, fee_paid=state not in ("submitted",), fee_reference="Counter" if state != "submitted" else "", assessment_score=Decimal(dice.randint(55, 95)) if state in ("assessment", "approved") else None, created_at=NOW - timedelta(days=40 - 2 * n))
        db.add(row)
        db.flush()
        db.add(ApplicationEvent(application_id=row.id, to_status="submitted", actor="Online form", note="Application received"))
        if state != "submitted":
            db.add(ApplicationEvent(application_id=row.id, from_status="submitted", to_status=state, actor=people["receptionist"].full_name))
    db.add(NumberSequence(key="application", prefix="APP{yy}-", digits=4, next_value=len(states) + 1))

    for n, (title, body, who) in enumerate(c.CIRCULARS):
        circular = Announcement(title=title, body=body, audience={"audience": who, "class_ids": [], "section_ids": []}, channels=["email"], status="draft", author_id=people["principal"].user_id, approved_by=people["principal"].user_id)
        db.add(circular)
        db.flush()
        announcements.send(db, circular)
        circular.published_at = NOW - timedelta(days=2 + 6 * n)
        db.execute(update(Notification).where(Notification.announcement_id == circular.id).values(created_at=circular.published_at, read_at=circular.published_at + timedelta(hours=4) if n else None))
    db.add(Announcement(title="Science club visit to the tea museum", body="Class 10 A will visit the tea museum next Thursday morning. Please send ₹100 and a signed consent slip.", audience={"audience": ["parents"], "class_ids": [], "section_ids": [str(world["home"].id)]}, channels=["email"], status="pending", author_id=people["teacher"].user_id))
    talk = Conversation(student_id=child.id, guardian_id=parent.id, employee_id=people["teacher"].id, last_message_at=NOW - timedelta(hours=5), guardian_read_at=NOW)
    db.add(talk)
    db.flush()
    db.add_all([Message(conversation_id=talk.id, author_id=people["teacher"].user_id, author_name=people["teacher"].full_name, from_staff=True, body=f"{child.full_name.split()[0]} asked excellent questions in the light experiment today.", created_at=NOW - timedelta(days=1)),
                Message(conversation_id=talk.id, author_id=parent.user_id, author_name=parent.full_name, body="Thank you for telling us. Is there a book you would suggest at home?", created_at=NOW - timedelta(hours=5))])
    raised = (("transport", "Bus 1 has been late all week", "in_progress", -1, ""), ("facilities", "Broken tap near the junior block", "open", 4, ""), ("academic", "Too much homework on Mondays", "resolved", 2, "Class teachers have agreed to spread homework across the week."),
              ("safety", "Gate left open after 4 pm", "open", 1, ""), ("fees", "Receipt shows the wrong month", "closed", -8, "A corrected receipt was issued and emailed."))
    for n, (kind, subject, state, days, resolution) in enumerate(raised, 1):
        row = Complaint(number=f"CMP{TODAY:%y}-{n:04d}", category=kind, subject=subject, body=f"{subject}. Please look into this and let us know.", raised_by=parent.user_id if n == 1 else None, raised_by_name=parent.full_name if n == 1 else b.name("female"), student_id=child.id if n == 1 else dice.choice(students).id, due_on=TODAY + timedelta(days=days),
                        status=state, assigned_to=people["transport_manager" if n == 1 else "receptionist"].id if state != "open" else None, resolution=resolution)
        db.add(row)
        db.flush()
        if n == 1:
            db.add(ComplaintUpdate(complaint_id=row.id, author_name=people["transport_manager"].full_name, body="We are changing the route from Monday to avoid the road works."))
    db.add(NumberSequence(key="complaint", prefix="CMP{yy}-", digits=4, next_value=6))
    meeting = MeetingDay(title="Parent-teacher meeting", held_on=TODAY + timedelta(days=17 - (1 if (TODAY + timedelta(days=17)).weekday() == 6 else 0)), venue="Main hall", class_ids=[str(classes[10].id)])
    db.add(meeting)
    db.flush()
    db.add_all(MeetingSlot(meeting_id=meeting.id, employee_id=people[p].id, starts_at=at(meeting.held_on, 9 + n // 6, n % 6 * 10)) for p in ("teacher", "teacher2", "teacher3") for n in range(12))

    for n in range(9):
        came = NOW - timedelta(minutes=35 * n + 10)
        db.add(Visitor(full_name=b.name(dice.choice(["female", "male"])), phone=b.number(), purpose=dice.choice(["parent", "admission", "vendor", "official"]), meeting=dice.choice(["Principal", "Accounts office", "Class teacher"]), badge_no=f"V{n + 1:02d}", arrived_at=came, left_at=came + timedelta(minutes=25) if n > 2 else None))
    db.add(GatePass(number=f"GP{TODAY:%y}-0001", student_id=students[40].id, reason="Doctor's appointment. Authorised by the mother", collected_by="Grandfather", relation="Grandfather", issued_by=people["receptionist"].user_id))
    db.add(NumberSequence(key="gate_pass", prefix="GP{yy}-", digits=4, next_value=2))
    db.add_all([CallLog(caller=b.name("female"), phone=b.number(), subject="Asked about Class 1 admission", called_at=NOW - timedelta(hours=2), follow_up_at=NOW + timedelta(hours=4)), Parcel(party="Lab and Learn", recipient="Science department", courier="Sample Courier", handled_at=NOW - timedelta(hours=3)),
                Appointment(visitor_name=b.name("male"), phone=b.number(), employee_id=people["principal"].id, purpose="Admission of two children", starts_at=at(TODAY, 15))])

    for title, kind, days, state in (("Annual day", "celebration", 24, "published"), ("Inter-house quiz", "competition", 10, "published"), ("Cross-country run", "sports", -30, "completed"), ("Pottery workshop", "workshop", 32, "draft")):
        event = SchoolEvent(title=title, kind=kind, venue=dice.choice(["Main hall", "Sports field", "Art room"]), starts_at=at(TODAY + timedelta(days=days), 10), ends_at=at(TODAY + timedelta(days=days), 13), coordinator_id=people["teacher3"].id, status=state, needs_consent=kind == "celebration", description="Open to all classes from 6 upwards.")
        db.add(event)
        db.flush()
        if state != "draft":
            db.add_all(EventRegistration(event_id=event.id, student_id=s.id, status="attended" if days < 0 else "registered", position=("First", "Second", "Third", "")[min(n, 3)] if days < 0 else "") for n, s in enumerate(dice.sample(students, 22)))
    for title, kind, level in (("First in the district science quiz", "academic", "district"), ("State under-17 badminton, quarter-final", "sports", "state"), ("Best soloist, inter-school music", "arts", "district"), ("100 days of reading", "academic", "school")):
        db.add(Achievement(student_id=(child if level == "school" else dice.choice(students)).id, title=title, category=kind, level=level, awarded_on=TODAY - timedelta(days=dice.randint(10, 150))))

    for n, (kind, severity, text_, state) in enumerate((("behaviour", "low", "Repeatedly talking during the test.", "closed"), ("bullying", "high", "A younger student reported being teased on the bus.", "under_review"), ("positive", "low", "Helped a new classmate settle in all week.", "closed"))):
        incident = Incident(student_id=(child if kind == "positive" else students[100 + n]).id, happened_on=TODAY - timedelta(days=6 + n * 9), category=kind, severity=severity, description=text_, status=state, reported_by=people["teacher"].user_id, parent_informed_at=NOW - timedelta(days=5) if kind != "bullying" else None)
        db.add(incident)
        db.flush()
        if kind == "behaviour":
            db.add(DisciplinaryAction(incident_id=incident.id, kind="warning", from_date=incident.happened_on, details="Spoke with the student after class."))
    db.add(CounsellingSession(student_id=students[101].id, counsellor_id=people["counsellor"].id, scheduled_at=at(TODAY + timedelta(days=1), 11), reason="Follow-up", notes_confidential="Fictional sample note for the demo."))
    db.add(StudentLeave(student_id=[s for s, sec, *_ in world["links"] if sec.id == world["home"].id][3].id, from_date=TODAY + timedelta(days=1), to_date=TODAY + timedelta(days=2), reason="Family wedding in Madurai"))
    db.flush()


def pay_staff(b: Builder, db: Any, world: dict[str, Any], hr_ctx: Ctx, head_ctx: Ctx) -> None:
    parts = {p.code: p.id for p in db.scalars(select(SalaryComponent))}
    for person in world["staff"]:
        basic = (b.dice.randint(24, 46) if person.is_teaching else b.dice.randint(16, 30)) * 100_000
        structure = SalaryStructure(employee_id=person.id, effective_from=START)
        db.add(structure)
        db.flush()
        for code, amount, share in (("BASIC", basic, 0), ("DA", 0, 12), ("HRA", 0, 20), ("TA", 160_000, 0), ("PF", 0, 12), ("PT", 20_000, 0)):
            db.add(SalaryLine(structure_id=structure.id, component_id=parts[code], amount_paise=amount, percent=share))
    types = {t.code: t.id for t in db.scalars(select(LeaveType))}
    for n, (days, status) in enumerate(((3, "pending"), (6, "pending"), (-12, "approved"), (9, "approved"))):
        person = world["teams"]["Humanities"][n % len(world["teams"]["Humanities"])] if n else world["teams"]["Languages"][-1]
        db.add(LeaveRequest(employee_id=person.id, leave_type_id=types["CL" if n % 2 else "SL"], from_date=TODAY + timedelta(days=days), to_date=TODAY + timedelta(days=days + 1), days=2, reason=b.dice.choice(["Family function", "Medical check-up", "Travel to home town"]), status=status))
    db.flush()
    month = TODAY.replace(day=1)
    for back in (2, 1):
        first = date(month.year if month.month > back else month.year - 1, (month.month - back - 1) % 12 + 1, 1)
        run = hr.run_payroll(db, hr_ctx, first)
        hr.decide_payroll(db, head_ctx, run.id, "approve", None)
        if back == 2:
            hr.decide_payroll(db, hr_ctx, run.id, "pay", first.replace(day=calendar.monthrange(first.year, first.month)[1]))


def platform_samples(password_hash: str) -> None:
    """Extra tenants with billing only, so the platform console has something to show."""
    with platform_session() as db:
        for email, name, role in (("owner@satrika.example", "Platform Owner", "owner"), ("support@satrika.example", "Support Desk", "support"), ("finance@satrika.example", "Finance Desk", "finance")):
            db.add(User(full_name=name, email=email, password_hash=password_hash, email_verified_at=NOW, platform_role=role))
        plans = {p.code: p for p in db.scalars(select(Plan))}
        rows = (("Banyan Tree Public School", "Mysuru", "Karnataka", "professional", "annual", "active", 640), ("River Bend School", "Nashik", "Maharashtra", "professional", "monthly", "active", 410), ("Little Lamps School", "Jaipur", "Rajasthan", "starter", "monthly", "past_due", 180),
                ("Sunrise Hills Academy", "Shillong", "Meghalaya", "professional", "monthly", "trialing", 95), ("Lotus Lane School", "Indore", "Madhya Pradesh", "starter", "monthly", "suspended", 120))
        for n, (name, city, state, plan, cycle, status, size) in enumerate(rows):
            tenant, _ = identity.create_school(db, name=name, email=f"office@{name.split()[0].lower()}.example", phone=None, city=city, state=state, board_code="cbse", status="suspended" if status == "suspended" else "active")
            tenant.settings = {"demo": True}
            tenant.created_at = NOW - timedelta(days=200 - n * 40)
            price = plans[plan].annual_paise if cycle == "annual" else plans[plan].monthly_paise
            begin = TODAY - timedelta(days=11 + n)
            db.add(Subscription(tenant_id=tenant.id, plan_id=plans[plan].id, cycle=cycle, status=status, price_paise=price, period_start=begin, period_end=begin + timedelta(days=364 if cycle == "annual" else 29), grace_until=TODAY + timedelta(days=6) if status == "past_due" else None))
            for back in range(0 if status in ("past_due", "suspended") else 1, 1 if cycle == "annual" else 5):
                day = begin - timedelta(days=30 * back)
                invoice = SaasInvoice(tenant_id=tenant.id, number=f"DEMO-S{n}{back:02d}", description=f"{plans[plan].name}, {cycle} plan", amount_paise=price, status="due" if back == 0 else "paid", issued_on=day, due_on=day + timedelta(days=7), period_start=day, period_end=day + timedelta(days=29), paid_at=at(day) if back else None)
                if status == "trialing":
                    break
                db.add(invoice)
                db.flush()
                if back:
                    db.add(SaasPayment(tenant_id=tenant.id, invoice_id=invoice.id, amount_paise=price, method="simulated", reference=f"SIM-{n}{back}", created_at=at(day)))
            db.add_all(UsageSnapshot(tenant_id=tenant.id, day=TODAY - timedelta(days=d), students=size - d // 6, staff=size // 14, active_users=size // 3 - d % 7, storage_bytes=(900 - d * 6) * 1_000_000) for d in range(45, 0, -3))
        db.add_all([Lead(kind="demo", name="Sample Visitor", email="visitor@school.example", school="Hill Top School", students="300 to 600", message="We would like to see the fee module."), Lead(kind="contact", name="Another Visitor", email="hello@school.example", message="Do you support state boards?")])


def reset_demo() -> None:
    """Deletes the demo schools and accounts only. Schools registered by hand are left alone."""
    engine = create_engine(settings.owner_database_url)
    with engine.begin() as db:
        ids = list(db.scalars(text("SELECT id FROM tenants WHERE settings->>'demo' = 'true'")))
        emails = [f"%@{d}" for d in DEMO_DOMAINS]
        if ids:
            db.execute(text("UPDATE departments SET head_id = NULL WHERE tenant_id = ANY(:t)"), {"t": ids})
            db.execute(text("UPDATE classes SET next_class_id = NULL WHERE tenant_id = ANY(:t)"), {"t": ids})
            db.execute(text("UPDATE lessons SET prerequisite_id = NULL WHERE tenant_id = ANY(:t)"), {"t": ids})
            for table in reversed(metadata.sorted_tables):
                if "tenant_id" in table.c:
                    db.execute(delete(table).where(table.c.tenant_id.in_(ids)))
            db.execute(text("DELETE FROM tenants WHERE id = ANY(:t)"), {"t": ids})
        db.execute(text("DELETE FROM users u WHERE (email LIKE ANY(:e) OR username LIKE '%@nilgiri' OR username LIKE '%@coral') AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = u.id)"), {"e": emails})
        db.execute(text("DELETE FROM leads WHERE email LIKE '%@school.example'"))
    engine.dispose()


def school(name: str, domain: str, city: tuple[str, str, str], board: str, plan: str, password_hash: str, seed: int, color: str) -> Builder:
    with platform_session() as db:
        tenant, roles = identity.create_school(db, name=name, email=f"office@{domain}", phone="+91 50000 00000", city=city[0], state=city[1], board_code=board, status="active")
        tenant.address, tenant.pincode, tenant.principal_name, tenant.brand_color = "Hill Road", city[2], "", color
        tenant.settings = {"demo": True, "channels": {"email": False, "sms": False, "whatsapp": False, "push": False}}
        tenant.onboarding = {"completed_at": NOW.isoformat()}
        chosen = db.scalars(select(Plan).where(Plan.code == plan)).one()
        begin = TODAY - timedelta(days=9)
        db.add(Subscription(tenant_id=tenant.id, plan_id=chosen.id, status="active", price_paise=chosen.monthly_paise, period_start=begin, period_end=begin + timedelta(days=29)))
        for back in (0, 1, 2):
            day = begin - timedelta(days=30 * back)
            invoice = SaasInvoice(tenant_id=tenant.id, number=f"DEMO-{seed}{back:02d}", description=f"{chosen.name}, monthly plan", amount_paise=chosen.monthly_paise, status="paid", issued_on=day, due_on=day + timedelta(days=7), period_start=day, period_end=day + timedelta(days=29), paid_at=at(day))
            db.add(invoice)
            db.flush()
            db.add(SaasPayment(tenant_id=tenant.id, invoice_id=invoice.id, amount_paise=chosen.monthly_paise, method="simulated", reference=f"SIM-{seed}{back}", created_at=at(day)))
        return Builder(tenant.id, {code: r.id for code, r in roles.items()}, domain, password_hash, seed)


def finish(b: Builder) -> None:
    with platform_session() as db:
        tenant = db.get_one(Tenant, b.id)
        tenant.settings = {k: v for k, v in tenant.settings.items() if k != "channels"}
        tenant.principal_name = db.scalar(select(Employee.full_name).join(Designation, Designation.id == Employee.designation_id).where(Employee.tenant_id == b.id, Designation.name == "Principal").limit(1)) or ""
    cache.bump_tenant(b.id)


def say(started: datetime, step: str) -> None:
    print(f"{(datetime.now(UTC) - started).total_seconds():5.1f}s  {step}", flush=True)


def fill_nilgiri(main: Builder, started: datetime) -> None:
    with tenant_session(main.id) as db:
        world = base(main, db, "cbse", (1, 12), ["A", "B"], {"Languages": 9, "Mathematics": 6, "Science": 8, "Humanities": 4, "Arts and sport": 4, "Computing": 3})
        world["city"] = ("Coonoor", "Tamil Nadu", "643101")
        assign_teachers(main, db, world, (10, "A"))
        enrol_students(main, db, world, (12, 16))
        say(started, "People")
        world["home"] = home = next(sec for _, sec, level, *_ in world["links"] if level == 10 and sec.name == "A")
        people = world["people"]
        admin, principal, accountant, hr_person = (main.ctx(people[r].user_id, people[r].full_name, people[r].id) for r in ("school_admin", "principal", "accountant", "hr_manager"))
        # The demo parent has one child in 10 A and a younger one, so the child switcher has work to do.
        child, parent = next((s, parents[0][0]) for s, sec, _, _, parents in world["links"] if sec.id == home.id)
        world["child"] = child
        younger = next(s for s, _, level, _, parents in world["links"] if level == 5 and all(p.id != parent.id for p, _ in parents))
        db.add(StudentGuardian(student_id=younger.id, guardian_id=parent.id, relation="guardian"))
        record_attendance(main, db, world, 100, home.id)
        say(started, "Attendance")
        set_up_fees(main, db, world, accountant, [("Classes 1 to 5", 1, 5, 14_500), ("Classes 6 to 10", 6, 10, 17_800), ("Classes 11 and 12", 11, 12, 21_500)])
        say(started, "Fees")
        hold_exams(main, db, world, principal, range(6, 13))
        exams.build_report_cards(db, principal, world["year"], home.id)
        exams.publish_report_cards(db, principal, world["year"], home.id)
        say(started, "Examinations")
        plan = Timetable(academic_year_id=world["year"].id, name="Main timetable")
        db.add(plan)
        db.flush()
        timetable.fill(db, admin, plan.id, [0, 1, 2, 3, 4, 5])
        timetable.publish(db, admin, plan.id)
        say(started, "Timetable")
        teach(main, db, world, admin, home, child)
        departments(main, db, world, admin)
        say(started, "Learning and departments")
        with platform_session(main.id) as pdb:
            parent_user = main.account(pdb, parent.full_name, "parent", email="parent@nilgiri.example")
            student_user = main.account(pdb, child.full_name, "student", username="student@nilgiri")
        parent.user_id, parent.email, child.user_id = parent_user, "parent@nilgiri.example", student_user
        db.flush()
        daily_life(main, db, world, admin, child, parent)
        pay_staff(main, db, world, hr_person, principal)
        say(started, "Daily life and payroll")
    finish(main)


def fill_coral(second: Builder, started: datetime) -> None:
    with tenant_session(second.id) as db:
        world = base(second, db, "cisce", (1, 10), ["A"], {"Languages": 4, "Mathematics": 3, "Science": 3, "Humanities": 2, "Arts and sport": 2, "Computing": 1})
        world["city"] = ("Kochi", "Kerala", "682001")
        assign_teachers(second, db, world, (10, "A"))
        enrol_students(second, db, world, (7, 10))
        record_attendance(second, db, world, 40, None)
        person = world["people"]["accountant"]
        set_up_fees(second, db, world, second.ctx(person.user_id, person.full_name, person.id), [("All classes", 1, 10, 12_000)])
    finish(second)
    say(started, "Second school")


def run(reset: bool = False) -> None:
    password = settings.demo_password.get_secret_value()
    check_password_strength(password)
    with platform_session() as db:
        exists = db.scalar(select(Tenant.id).where(Tenant.settings["demo"].as_boolean()).limit(1))
    if exists and not reset:
        print("The demo schools already exist. Use --reset to delete and recreate them.")
        return
    reset_demo()
    hashed = hash_password(password)
    started = datetime.now(UTC)

    main = school("Nilgiri Valley School", "nilgiri.example", ("Coonoor", "Tamil Nadu", "643101"), "cbse", "enterprise", hashed, 1, "#1F4D3F")
    second = school("Coral Coast Academy", "coral.example", ("Kochi", "Kerala", "682001"), "cisce", "starter", hashed, 2, "#7A3B2E")
    # A forked child must not reuse its parent's database connections.
    with ProcessPoolExecutor(2, mp_context=get_context("fork"), initializer=forget_connections) as pool:
        for job in [pool.submit(fill_nilgiri, main, started), pool.submit(fill_coral, second, started)]:
            job.result()

    with platform_session() as db:
        # The Nilgiri principal also looks after Coral Coast, which shows the school switcher.
        user = db.scalars(select(User).where(User.email == "principal@nilgiri.example")).one()
        identity.add_membership(db, second.id, user.id, [second.roles["school_admin"]])
        ticket = SupportTicket(tenant_id=main.id, number=f"T{TODAY:%y}-0001", subject="Can we print receipts two to a page?", category="question", opened_by=db.scalar(select(User.id).where(User.email == "accounts@nilgiri.example")), last_reply_at=NOW - timedelta(hours=3))
        db.add_all([ticket, NumberSequence(tenant_id=main.id, key="ticket", prefix="T{yy}-", digits=4, next_value=2)])
        db.flush()
        db.add(TicketMessage(tenant_id=main.id, ticket_id=ticket.id, author_name="Accounts, Nilgiri Valley School", body="We would like to save paper at the counter."))
    platform_samples(hashed)
    from app.modules.platform.usage import snapshot

    snapshot(TODAY)
    say(started, "Platform")
    print(f"\nEvery demo account uses the password in DEMO_PASSWORD ({len(password)} characters, in the .env file).")
    print("Sign in as: owner@satrika.example; admin, principal, teacher, accounts, hr, exams, library, transport, reception, hostel, counsellor, stores or parent @nilgiri.example; student@nilgiri; admin@coral.example")
