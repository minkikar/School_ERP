import type { Feature, Permission } from "../lib/names";
import type { Icon } from "../ui/icons";
import * as I from "../ui/icons";

export type NavItem = { key: string; label: string; to: string; icon: Icon; needs?: Permission[]; feature?: Feature };

const item = (key: string, label: string, to: string, icon: Icon, needs?: Permission[], feature?: Feature): NavItem => ({ key, label, to, icon, needs, feature });

export const ITEMS: NavItem[] = [
  item("home", "Home", "/app", I.House),
  item("students", "Students", "/app/students", I.Student, ["students.read"]),
  item("admissions", "Admissions", "/app/admissions", I.ClipboardText, ["admissions.read"]),
  item("staff", "Staff", "/app/staff", I.IdentificationCard, ["hr.read"]),
  item("attendance", "Attendance", "/app/attendance", I.CalendarCheck, ["attendance.read"]),
  item("timetable", "Timetable", "/app/timetable", I.Table, ["timetable.read"]),
  item("academics", "Classes and subjects", "/app/academics", I.Notebook, ["academics.write"]),
  item("syllabus", "Syllabus", "/app/syllabus", I.ListChecks, ["academics.plan", "academics.write"]),
  item("lesson-plans", "Lesson plans", "/app/lesson-plans", I.FileText, ["academics.plan", "academics.write"]),
  item("calendar", "Calendar", "/app/calendar", I.CalendarBlank, ["academics.read"]),
  item("exams", "Examinations", "/app/exams", I.Exam, ["exams.manage", "exams.verify", "exams.publish"]),
  item("marks", "Marks", "/app/exams/marks", I.PencilSimple, ["exams.marks", "exams.verify"]),
  item("report-cards", "Report cards", "/app/report-cards", I.GraduationCap, ["exams.read"]),
  item("courses", "Courses", "/app/courses", I.BookOpen, ["lms.read"], "lms"),
  item("assignments", "Homework and assignments", "/app/assignments", I.TextAlignLeft, ["lms.author"], "lms"),
  item("question-banks", "Question banks", "/app/question-banks", I.Question, ["lms.author"], "lms"),
  item("fees", "Fees", "/app/fees", I.CurrencyInr, ["fees.read"]),
  item("receipts", "Receipts", "/app/fees/receipts", I.Receipt, ["fees.read"]),
  item("expenses", "Expenses", "/app/expenses", I.Wallet, ["finance.read"]),
  item("reconciliation", "Bank matching", "/app/reconciliation", I.Bank, ["finance.read"]),
  item("hr-leave", "Staff leave", "/app/hr/leave", I.Door, ["hr.leave", "hr.read"]),
  item("staff-attendance", "Staff attendance", "/app/hr/attendance", I.Clock, ["hr.attendance", "hr.read"]),
  item("payroll", "Payroll", "/app/payroll", I.CreditCard, ["payroll.read"], "payroll"),
  item("library", "Library", "/app/library", I.Books, ["library.read"], "library"),
  item("transport", "Transport", "/app/transport", I.Bus, ["transport.read"], "transport"),
  item("hostel", "Hostel", "/app/hostel", I.Bed, ["hostel.read"], "hostel"),
  item("inventory", "Stock and assets", "/app/inventory", I.Package, ["inventory.read"], "inventory"),
  item("canteen", "Canteen", "/app/canteen", I.ForkKnife, ["canteen.read"], "canteen"),
  item("front-office", "Front office", "/app/front-office", I.Buildings, ["front_office.read"]),
  item("events", "Events", "/app/events", I.Flag, ["events.write"]),
  item("discipline", "Discipline", "/app/discipline", I.ShieldWarning, ["discipline.read"]),
  item("counselling", "Counselling", "/app/counselling", I.HandHeart, ["counselling.read"]),
  item("circulars", "Circulars", "/app/circulars", I.Megaphone, ["communication.read"]),
  item("messages", "Messages", "/app/messages", I.ChatsCircle, ["messages.use"]),
  item("complaints", "Complaints", "/app/complaints", I.WarningCircle, ["complaints.read"]),
  item("meetings", "Parent meetings", "/app/meetings", I.UsersThree, ["communication.send"]),
  item("documents", "Certificates and ID cards", "/app/documents", I.Certificate, ["documents.issue"]),
  item("reports", "Reports", "/app/reports", I.ChartBar, ["reports.read"]),
  item("my-leave", "My leave", "/app/my-leave", I.Door),
  item("my-payslips", "My payslips", "/app/my-payslips", I.CreditCard),
  item("settings", "Settings", "/app/settings", I.Gear, ["school.read", "users.read"]),
  item("support", "Help and support", "/app/support", I.Headset, ["support.use"]),
];

/** What each portal does every day, in the order the day needs it. */
const DAILY: Record<string, string[]> = {
  teacher: ["home", "attendance", "timetable", "courses", "assignments", "marks", "students", "messages"],
  accounts: ["home", "fees", "receipts", "expenses", "reconciliation", "students"],
  hr: ["home", "staff", "staff-attendance", "hr-leave", "payroll", "documents"],
  exams: ["home", "exams", "marks", "report-cards", "question-banks", "documents"],
  library: ["home", "library", "students"],
  transport: ["home", "transport", "students"],
  hostel: ["home", "hostel", "complaints", "students"],
  inventory: ["home", "inventory", "canteen"],
  front_office: ["home", "front-office", "admissions", "complaints", "students"],
  counsellor: ["home", "counselling", "discipline", "students", "messages"],
  staff: ["home", "events", "students"],
};

const GROUPS: [string, string[]][] = [
  ["", ["home"]],
  ["People", ["students", "admissions", "staff"]],
  ["School day", ["attendance", "timetable", "calendar", "academics", "syllabus", "lesson-plans"]],
  ["Assessment and learning", ["exams", "marks", "report-cards", "courses", "assignments", "question-banks"]],
  ["Money and staff", ["fees", "receipts", "expenses", "reconciliation", "payroll", "hr-leave", "staff-attendance"]],
  ["Families", ["circulars", "messages", "complaints", "meetings", "events"]],
  ["Departments", ["front-office", "library", "transport", "hostel", "inventory", "canteen"]],
  ["Care", ["discipline", "counselling"]],
  ["Records", ["documents", "reports"]],
  ["You", ["my-leave", "my-payslips", "support", "settings"]],
];

export type NavGroup = { title: string; items: NavItem[] };

export function navFor(portal: string, can: (...p: Permission[]) => boolean, has: (feature: Feature) => boolean, isStaff: boolean): NavGroup[] {
  const allowed = new Map(
    ITEMS.filter((i) => (!i.needs || can(...i.needs)) && (!i.feature || has(i.feature)) && (isStaff || !["my-leave", "my-payslips"].includes(i.key))).map((i) => [i.key, i]),
  );
  const pick = (keys: string[]) => keys.map((key) => allowed.get(key)).filter((i): i is NavItem => Boolean(i));
  const daily = DAILY[portal];
  if (!daily) return GROUPS.map(([title, keys]) => ({ title, items: pick(keys) })).filter((g) => g.items.length);
  const first = pick(daily);
  const rest = [...allowed.values()].filter((i) => !first.includes(i));
  return [{ title: "", items: first }, { title: "Also", items: rest }].filter((g) => g.items.length);
}
