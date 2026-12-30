import { type ComponentType, type ReactNode, Suspense, lazy, useState } from "react";
import { Navigate, Outlet, type RouteObject, createBrowserRouter, isRouteErrorResponse, useLocation, useRouteError } from "react-router";
import { navFor } from "./app/nav";
import { Shell } from "./app/shell";
import { ChildProvider, ChildSwitch, NoChildren, useChildren } from "./family/child";
import { homeOf, useMe, useSession } from "./lib/session";
import { Button, Empty, Loading } from "./ui/basic";
import * as I from "./ui/icons";
import type { NavGroup, NavItem } from "./app/nav";
import { AuthFrame } from "./site/frame";

/** Each area of the product is its own download, fetched the first time someone opens it. */
function pages<T extends Record<string, unknown>>(load: () => Promise<T>) {
  return (name: keyof T & string) => lazy(async () => ({ default: (await load())[name] as ComponentType }));
}

const auth = pages(() => import("./site/auth"));
const site = pages(() => import("./site/pages"));
const siteHome = pages(() => import("./site/home"));
const siteLayout = pages(() => import("./site/layout"));
const home = pages(() => import("./staff/home"));
const students = pages(() => import("./staff/students"));
const admissions = pages(() => import("./staff/admissions"));
const people = pages(() => import("./staff/people"));
const attendance = pages(() => import("./staff/attendance"));
const timetable = pages(() => import("./staff/timetable"));
const academics = pages(() => import("./staff/academics"));
const exams = pages(() => import("./staff/exams"));
const fees = pages(() => import("./staff/fees"));
const finance = pages(() => import("./staff/finance"));
const hr = pages(() => import("./staff/hr"));
const courses = pages(() => import("./staff/courses"));
const assignments = pages(() => import("./staff/assignments"));
const quizzes = pages(() => import("./staff/quizzes"));
const communication = pages(() => import("./staff/communication"));
const documents = pages(() => import("./staff/documents"));
const reports = pages(() => import("./staff/reports"));
const settings = pages(() => import("./staff/settings"));
const welfare = pages(() => import("./staff/welfare"));
const one = (load: () => Promise<{ default: ComponentType }>) => lazy(load);
const family = pages(() => import("./family/pages"));
const learn = pages(() => import("./learn/index"));
const quiz = pages(() => import("./learn/quiz"));
const console_ = pages(() => import("./console/index"));

const at = (path: string, Page: ComponentType): RouteObject => ({ path, element: <Page /> });
const index = (Page: ComponentType): RouteObject => ({ index: true, element: <Page /> });

// Who may open what ------------------------------------------------------------------------------------------------

function Guard({ area, children }: { area: string; children: ReactNode }) {
  const { me, ready } = useSession();
  const { pathname, search } = useLocation();
  if (!ready) return <Loading rows={6} className="mx-auto max-w-3xl !py-16" />;
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(pathname + search)}`} replace />;
  const own = homeOf(me);
  if (own !== area) {
    // Messages to families link to the parent portal. A student opens the same page in their own.
    const same = me.portal === "student" && area === "/family" ? pathname.replace("/family", "/learn").replace("/homework", "/assignments") + search : own;
    return <Navigate to={same} replace />;
  }
  if (me.school?.status === "suspended") return <Suspended />;
  return children;
}

function Suspended() {
  const { me, signOut } = useSession();
  return <AuthFrame title="This school's account is suspended" intro={`Nobody at ${me?.school?.name} can work in Satrika until it is restored. Your records are safe. A school administrator can contact Satrika support.`}><p className="px-5 pb-6"><Button onClick={() => void signOut()}>Sign out</Button></p></AuthFrame>;
}

function Home() {
  const { me, ready } = useSession();
  if (!ready) return <Loading />;
  return <Navigate to={me ? homeOf(me) : "/login"} replace />;
}

function NoSchool() {
  const { signOut, me } = useSession();
  if (!me) return <Navigate to="/login" replace />;
  return <AuthFrame title="You don't belong to a school yet" intro="Your access may have ended. Ask your school office to invite you again."><p className="px-5 pb-6"><Button onClick={() => void signOut()}>Sign out</Button></p></AuthFrame>;
}

/** Shown when a page fails to draw or a new version replaced the files it needs. */
function Crash() {
  const error = useRouteError();
  const missing = isRouteErrorResponse(error) && error.status === 404;
  if (missing) return <Navigate to="/not-found" replace />;
  return <AuthFrame title="This page didn't load" intro="Something went wrong on our side, or Satrika was just updated. Loading it again usually fixes it."><p className="flex gap-2 px-5 pb-6"><Button look="primary" onClick={() => location.reload()}>Load again</Button><Button onClick={() => location.assign("/home")}>Go to the start</Button></p></AuthFrame>;
}

// Shells -----------------------------------------------------------------------------------------------------------------

function StaffShell() {
  const { portal, employee_id } = useMe();
  const { can, has } = useSession();
  const groups = navFor(portal, can, has, Boolean(employee_id));
  return <Shell groups={groups} bottom={groups.flatMap((g) => g.items).slice(0, 4)} />;
}

const nav = (key: string, label: string, to: string, icon: I.Icon): NavItem => ({ key, label, to, icon });

function FamilyShell() {
  const { child } = useChildren();
  const { has } = useSession();
  const groups: NavGroup[] = [
    { title: "", items: [nav("home", "Home", "/family", I.House), nav("attendance", "Attendance", "/family/attendance", I.CalendarCheck), nav("fees", "Fees", "/family/fees", I.CurrencyInr), nav("results", "Results", "/family/results", I.GraduationCap), nav("messages", "Messages", "/family/messages", I.ChatsCircle)] },
    { title: "School work", items: [nav("homework", "Homework", "/family/homework", I.TextAlignLeft), ...(has("lms") ? [nav("learning", "Online learning", "/family/learning", I.BookOpen)] : []), nav("exams", "Examinations", "/family/exams", I.Exam), nav("timetable", "Timetable", "/family/timetable", I.Table)] },
    { title: "School life", items: [nav("notices", "Circulars", "/family/notices", I.Megaphone), nav("calendar", "Calendar", "/family/calendar", I.CalendarBlank), nav("events", "Events", "/family/events", I.Flag), nav("meetings", "Teacher meetings", "/family/meetings", I.UsersThree), ...(has("transport") ? [nav("transport", "School bus", "/family/transport", I.Bus)] : []), ...(has("library") ? [nav("library", "Library", "/family/library", I.Books)] : [])] },
    { title: "Records and help", items: [nav("profile", "Child's record", "/family/profile", I.IdentificationCard), nav("conduct", "Conduct and care", "/family/conduct", I.HandHeart), nav("complaints", "Concerns", "/family/complaints", I.WarningCircle), nav("privacy", "Privacy and consent", "/family/privacy", I.ShieldCheck)] },
  ];
  return <Shell groups={groups} bottom={groups[0].items} search={false} under={<ChildSwitch />} blocked={child ? undefined : <NoChildren />} />;
}

function LearnShell() {
  const { has } = useSession();
  const groups: NavGroup[] = [
    { title: "", items: [nav("home", "Home", "/learn", I.House), ...(has("lms") ? [nav("courses", "Courses", "/learn/courses", I.BookOpen), nav("work", "Homework", "/learn/assignments", I.TextAlignLeft)] : []), nav("timetable", "Timetable", "/learn/timetable", I.Table), nav("results", "Results", "/learn/results", I.GraduationCap)] },
    { title: "More", items: [...(has("lms") ? [nav("grades", "Course grades", "/learn/grades", I.ChartLine)] : []), nav("exams", "Examinations", "/learn/exams", I.Exam), nav("attendance", "Attendance", "/learn/attendance", I.CalendarCheck), nav("notices", "Circulars", "/learn/notices", I.Megaphone), nav("calendar", "Calendar", "/learn/calendar", I.CalendarBlank), nav("events", "Events", "/learn/events", I.Flag), ...(has("library") ? [nav("library", "Library", "/learn/library", I.Books)] : []), nav("profile", "My record", "/learn/profile", I.IdentificationCard)] },
  ];
  return <Shell groups={groups} bottom={groups[0].items} search={false} />;
}

function ConsoleShell() {
  const { user } = useMe();
  const role = user.platform_role;
  const groups: NavGroup[] = [
    { title: "", items: [nav("home", "Overview", "/console", I.House), nav("schools", "Schools", "/console/schools", I.Buildings), nav("tickets", "Support", "/console/tickets", I.Headset), nav("leads", "Leads", "/console/leads", I.EnvelopeSimple)] },
    { title: "Billing", items: [nav("invoices", "Invoices", "/console/invoices", I.Receipt), nav("plans", "Plans", "/console/plans", I.Wallet)] },
    { title: "Platform", items: [...(role === "finance" ? [] : [nav("notices", "Notices", "/console/notices", I.Megaphone)]), nav("system", "System health", "/console/system", I.Gauge), nav("audit", "Audit log", "/console/audit", I.ListChecks), nav("settings", "Settings", "/console/settings", I.Gear)] },
  ];
  return <Shell groups={groups} bottom={groups[0].items} search={false} />;
}

/** Circulars open from a notification in every portal. */
function AnyNotices() {
  const { me, ready } = useSession();
  if (!ready) return <Loading />;
  return <Navigate to={me ? `${homeOf(me)}/notices` : "/login?next=/notices"} replace />;
}

function AccountFrame() {
  const { me, ready } = useSession();
  if (!ready) return <Loading />;
  if (!me) return <Navigate to="/login?next=/account" replace />;
  return <Account />;
}

const Account = auth("Account");
const SiteLayout = siteLayout("SiteLayout");
const Notices = communication("Notices");
const Messages = communication("Messages");
const NotFound = site("NotFound");
const Nothing = () => { const [now] = useState(() => location.pathname); return <Empty title="There is no page here">{now}</Empty>; };

export const router = createBrowserRouter([
  {
    element: <Suspense fallback={<Loading rows={6} className="mx-auto max-w-3xl !py-16" />}><Outlet /></Suspense>,
    errorElement: <Crash />,
    children: [
      { element: <SiteLayout />, children: [{ index: true, element: (() => { const Page = siteHome("default"); return <Page />; })() }, at("features", site("Features")), at("erp", site("Erp")), at("lms", site("Lms")), at("pricing", site("Pricing")), at("about", site("About")), at("contact", site("Contact")), at("demo", site("Demo")), at("terms", site("Terms")), at("privacy", site("PrivacyNotice")), at("not-found", NotFound), at("*", NotFound)] },
      at("login", auth("Login")), at("register", auth("Register")), at("forgot-password", auth("ForgotPassword")), at("reset-password", auth("ResetPassword")), at("verify-email", auth("VerifyEmail")), at("accept-invite", auth("AcceptInvite")), at("change-password", auth("ForcedPassword")),
      at("home", Home), at("no-school", NoSchool), at("notices", AnyNotices), at("account", AccountFrame), at("apply/:slug", site("Apply")), at("verify", site("Verify")), at("verify/:code", site("Verify")),
      {
        path: "app", element: <Guard area="/app"><StaffShell /></Guard>, children: [
          index(home("default")), at("setup", one(() => import("./staff/setup"))),
          at("students", students("default")), at("students/new", students("NewStudent")), at("students/:id", students("StudentPage")), at("admissions", admissions("default")), at("admissions/:id", admissions("ApplicationPage")), at("staff", people("default")), at("staff/:id", people("StaffPage")),
          at("attendance", attendance("default")), at("attendance/mark", attendance("MarkAttendance")), { path: "attendance/leave", element: <Navigate to="/app/attendance?tab=leave" replace /> }, { path: "attendance/corrections", element: <Navigate to="/app/attendance?tab=corrections" replace /> },
          at("timetable", timetable("default")), at("timetable/cover", timetable("Cover")), at("academics", academics("default")), at("syllabus", academics("Syllabus")), at("lesson-plans", academics("LessonPlans")), at("calendar", academics("Calendar")),
          at("exams", exams("default")), at("exams/marks", exams("Marks")), at("exams/marks/:id", exams("MarkSheet")), at("exams/rechecks", exams("Rechecks")), at("exams/:id", exams("ExamPage")), at("report-cards", exams("ReportCards")),
          at("courses", courses("default")), at("courses/:id", courses("CoursePage")), at("assignments", assignments("default")), at("assignments/:id", assignments("AssignmentPage")), at("quizzes/:id", quizzes("default")), at("question-banks", quizzes("QuestionBanks")), at("question-banks/:id", quizzes("QuestionBank")),
          at("fees", fees("default")), at("fees/receipts", fees("Receipts")), at("fees/approvals", fees("ApprovalsPage")), at("fees/students/:id", fees("FeeAccount")), at("expenses", finance("default")), at("reconciliation", finance("Reconciliation")),
          at("hr/leave", hr("default")), at("hr/attendance", people("StaffAttendance")), at("payroll", hr("Payroll")), at("my-leave", hr("MyLeave")), at("my-payslips", hr("MyPayslips")),
          at("library", one(() => import("./staff/library"))), at("transport", one(() => import("./staff/transport"))), at("hostel", one(() => import("./staff/hostel"))), at("inventory", one(() => import("./staff/inventory"))), { path: "inventory/requests", element: <Navigate to="/app/inventory?tab=requests" replace /> }, at("canteen", one(() => import("./staff/canteen"))), at("front-office", one(() => import("./staff/front-office"))), at("events", one(() => import("./staff/events"))),
          at("discipline", welfare("default")), at("counselling", welfare("Counselling")), at("circulars", communication("default")), at("notices", Notices), at("messages", Messages), at("complaints", communication("Complaints")), at("complaints/:id", communication("ComplaintPage")), at("meetings", communication("Meetings")),
          at("documents", documents("default")), at("reports", reports("default")), at("reports/:key", reports("Report")), at("support", settings("Support")), at("support/:id", settings("SupportTicket")), { path: "privacy", element: <Navigate to="/app/settings/privacy" replace /> },
          { path: "settings", element: (() => { const Page = settings("default"); return <Page />; })(), children: [index(settings("SchoolProfile")), at("rules", settings("SchoolRules")), at("people", settings("PeopleAccess")), at("roles", settings("Roles")), at("campuses", settings("Campuses")), at("privacy", settings("Privacy")), at("audit", settings("AuditLog")), at("plan", settings("Plan"))] },
          at("*", Nothing),
        ],
      },
      {
        path: "family", element: <Guard area="/family"><ChildProvider><FamilyShell /></ChildProvider></Guard>, children: [
          index(family("default")), at("attendance", family("Attendance")), at("timetable", family("Timetable")), at("homework", family("Homework")), { path: "assignments", element: <Navigate to="/family/homework" replace /> }, at("learning", family("Learning")), at("exams", family("Exams")), at("results", family("ResultsPage")), at("fees", family("Fees")), at("transport", family("TransportPage")), at("library", family("LibraryPage")), at("calendar", family("CalendarPage")),
          at("events", family("EventsPage")), at("meetings", family("MeetingsPage")), at("messages", Messages), at("complaints", family("ComplaintsPage")), at("conduct", family("ConductPage")), at("notices", Notices), at("profile", family("ProfilePage")), at("privacy", family("PrivacyPage")), at("*", Nothing),
        ],
      },
      {
        path: "learn", element: <Guard area="/learn"><ChildProvider><LearnShell /></ChildProvider></Guard>, children: [
          index(learn("default")), at("courses", learn("LearnCourses")), at("courses/:id", learn("LearnCourse")), at("lessons/:id", learn("LessonPage")), at("assignments", learn("LearnAssignments")), at("assignments/:id", learn("LearnAssignment")), at("grades", learn("LearnGrades")), at("quizzes/:id", quiz("QuizIntro")), at("attempts/:id", quiz("default")),
          at("timetable", family("Timetable")), at("exams", family("Exams")), at("results", family("ResultsPage")), at("attendance", family("Attendance")), at("library", family("LibraryPage")), at("calendar", family("CalendarPage")), at("events", family("EventsPage")), at("notices", Notices), at("profile", family("ProfilePage")), { path: "fees", element: <Navigate to="/learn" replace /> }, at("*", Nothing),
        ],
      },
      {
        path: "console", element: <Guard area="/console"><ConsoleShell /></Guard>, children: [
          index(console_("default")), at("schools", console_("Schools")), at("schools/:id", console_("SchoolDetail")), at("invoices", console_("Invoices")), at("plans", console_("Plans")), at("tickets", console_("Tickets")), at("tickets/:id", console_("Ticket")), at("leads", console_("Leads")), at("notices", console_("PlatformNotices")), at("audit", console_("PlatformAudit")), at("settings", console_("PlatformSettings")), at("system", console_("System")), at("*", Nothing),
        ],
      },
    ],
  },
]);
