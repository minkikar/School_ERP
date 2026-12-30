import { type ReactNode, lazy, useState } from "react";
import { Link, useNavigate } from "react-router";
import type { Row } from "../lib/api";
import { useApi } from "../lib/data";
import { count, date, dayMonth, longDate, money, moneyShort, monthYear, payMode, percent, plural, time, today, words } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Figures, LinkButton, Load, Notice, Status, Tag, TextLink, cx } from "../ui/basic";
import { Bars, Split, TimeChart } from "../ui/charts";
import { Lookup } from "../ui/form";
import { CalendarCheck, CaretRight } from "../ui/icons";
import { Page, Sheet } from "../ui/page";

const LibraryDesk = lazy(() => import("./library"));
const Transport = lazy(() => import("./transport"));
const Hostel = lazy(() => import("./hostel"));
const Inventory = lazy(() => import("./inventory"));
const FrontOffice = lazy(() => import("./front-office"));
const Counselling = lazy(() => import("./welfare").then((m) => ({ default: m.Counselling })));

const DESKS: Record<string, React.ComponentType> = { library: LibraryDesk, transport: Transport, hostel: Hostel, inventory: Inventory, front_office: FrontOffice, counsellor: Counselling };

export default function Home() {
  const { portal } = useMe();
  // People who run one desk start at that desk.
  const Desk = DESKS[portal];
  if (Desk) return <Desk />;
  if (portal === "teacher") return <TeacherHome />;
  if (portal === "accounts") return <AccountsHome />;
  if (portal === "hr") return <HrHome />;
  if (portal === "exams") return <ExamsHome />;
  if (portal === "principal") return <PrincipalHome />;
  return <AdminHome />;
}

/** A plain list of links, each saying how much is waiting. */
function Waiting({ rows, title = "Waiting for you" }: { rows: Row[]; title?: string }) {
  return (
    <Sheet title={title}>
      {rows.length ? (
        <ul className="divide-y divide-rule">
          {rows.map((r) => (
            <li key={r.label}>
              <Link to={r.link} className="flex items-center gap-3 px-4 py-2.5 no-underline hover:bg-canvas">
                <span className="min-w-7 text-lg font-semibold tabular-nums">{count(r.count)}</span>
                <span className="flex-1">{r.label}</span>
                <CaretRight aria-hidden size={14} className="text-faint" />
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 pb-4 text-soft">Nothing needs a decision right now.</p>
      )}
    </Sheet>
  );
}

function Agenda({ rows }: { rows: Row[] }) {
  return (
    <Sheet title="Coming up" actions={<TextLink to="/app/calendar" className="text-xs">Calendar</TextLink>}>
      {rows.length ? (
        <ul className="px-4 pb-3">
          {rows.map((e) => (
            <li key={e.id} className="flex gap-3 py-1.5">
              <span className="w-14 flex-none text-soft tabular-nums">{dayMonth(e.starts_on)}</span>
              <span className="min-w-0">{e.title}{e.kind === "holiday" && <span className="text-soft">, holiday</span>}</span>
            </li>
          ))}
        </ul>
      ) : <p className="px-4 pb-4 text-soft">No dates in the calendar yet.</p>}
    </Sheet>
  );
}

const intro = () => longDate(today());

function AttendanceToday({ data }: { data: Row }) {
  return (
    <Sheet title="Attendance today" actions={<TextLink to="/app/attendance" className="text-xs">Open attendance</TextLink>}>
      <Figures items={[
        { label: "Present", value: percent(data.percent), detail: data.marked ? `${count(data.present)} students` : "Not marked yet" },
        { label: "Absent", value: count(data.absent) }, { label: "On leave", value: count(data.on_leave) },
        { label: "Sections marked", value: `${data.marked} of ${data.sections}` },
      ]} />
      {data.waiting.length > 0 && (
        <p className="border-t border-rule px-4 py-2.5 text-soft">
          Still to mark: {data.waiting.map((w: Row, i: number) => <span key={w.section_id}>{i > 0 && ", "}<TextLink to={`/app/attendance/mark?section=${w.section_id}`}>{w.section}</TextLink></span>)}
          {data.sections - data.marked > data.waiting.length && ` and ${data.sections - data.marked - data.waiting.length} more`}
        </p>
      )}
    </Sheet>
  );
}

function FeesMoney({ data, collection }: { data: Row; collection: Row[] }) {
  return (
    <Sheet title="Fees" actions={<TextLink to="/app/fees" className="text-xs">Open fees</TextLink>}>
      <Figures items={[
        { label: "Received today", value: moneyShort(data.today_paise) }, { label: "This month", value: moneyShort(data.month_paise) },
        { label: "Overdue", value: moneyShort(data.overdue_paise), detail: plural(data.overdue_students, "student"), to: "/app/fees?tab=dues" }, { label: "Collected this year", value: percent(data.billed_paise ? Math.round((data.collected_paise / data.billed_paise) * 100) : null) },
      ]} />
      <TimeChart label="Fees received each day" shape="column" data={collection.map((c) => ({ x: c.date, amount: c.amount_paise }))} series={[{ key: "amount", label: "Received" }]} format={money} axis={moneyShort} height={180} />
    </Sheet>
  );
}

function AdminHome() {
  const { school } = useMe();
  const { can } = useSession();
  const query = useApi("/dashboard", undefined, { every: 120_000 });
  return (
    <Load query={query} rows={8}>
      {(d) => (
        <Page title="Today at school" intro={intro()} actions={<>{can("students.write") && <LinkButton to="/app/students/new" look="primary">Add a student</LinkButton>}{can("communication.send") && <LinkButton to="/app/circulars?new=1">Write a circular</LinkButton>}</>}
          aside={<>
            <Waiting rows={d.approvals} />
            {d.complaints && <Sheet title="Complaints"><Figures items={[{ label: "Open", value: count(d.complaints.open), to: "/app/complaints" }, { label: "Overdue", value: count(d.complaints.overdue), to: "/app/complaints" }]} /></Sheet>}
            <Agenda rows={d.agenda} />
            {d.full_sections?.length > 0 && <Sheet title="Full sections"><ul className="px-4 pb-3">{d.full_sections.map((s: Row) => <li key={s.section} className="flex justify-between py-1"><span>{s.section}</span><span className="tabular-nums text-soft">{s.students} of {s.capacity}</span></li>)}</ul></Sheet>}
          </>}>
          {school && !school.setup_complete && can("school.write") && <Notice title="Your school isn't fully set up" action={<LinkButton to="/app/setup" look="primary" small>Continue setup</LinkButton>}>Classes, subjects, staff and fees can be finished in any order.</Notice>}
          {d.attendance && <AttendanceToday data={d.attendance} />}
          {d.fees && <FeesMoney data={d.fees} collection={d.collection} />}
          {d.attendance_trend?.length > 1 && <Sheet title="Attendance over 45 days"><TimeChart label="Attendance percentage" data={d.attendance_trend.map((t: Row) => ({ x: t.date, value: t.percent }))} series={[{ key: "value", label: "Present" }]} format={percent} to={100} limit={{ value: 75, label: "75% minimum" }} /></Sheet>}
          <Sheet title="School at a glance">
            <Figures items={[
              { label: "Students", value: count(d.students), detail: d.new_students ? `${d.new_students} joined in 30 days` : undefined, to: "/app/students" },
              ...(d.staff ? [{ label: "Staff", value: count(d.staff.total), detail: d.staff.marked ? `${d.staff.present} present today` : "Attendance not marked", to: "/app/staff" }] : []),
              ...(d.admissions ? [{ label: "Open applications", value: count(d.admissions.open), to: "/app/admissions" }, { label: "Follow-ups due", value: count(d.admissions.follow_ups), to: "/app/admissions?tab=enquiries" }] : []),
            ]} />
          </Sheet>
        </Page>
      )}
    </Load>
  );
}

function PrincipalHome() {
  const query = useApi("/dashboard", undefined, { every: 120_000 });
  return (
    <Load query={query} rows={8}>
      {(d) => (
        <Page title="Principal's desk" intro={intro()} aside={<>
          {d.staff && <Sheet title="Staff away today" actions={<TextLink to="/app/timetable/cover" className="text-xs">Arrange cover</TextLink>}>
            {d.staff.away.length ? <ul className="px-4 pb-3">{d.staff.away.map((n: string) => <li key={n} className="py-1">{n}</li>)}</ul> : <p className="px-4 pb-4 text-soft">{d.staff.marked ? "Everyone is in." : "Staff attendance hasn't been marked yet."}</p>}
          </Sheet>}
          {d.complaints && <Sheet title="Complaints"><Figures items={[{ label: "Open", value: count(d.complaints.open), to: "/app/complaints" }, { label: "Overdue", value: count(d.complaints.overdue), to: "/app/complaints" }]} /></Sheet>}
          <Agenda rows={d.agenda} />
        </>}>
          <Waiting rows={d.approvals} title="Decisions waiting for you" />
          {d.attendance && <AttendanceToday data={d.attendance} />}
          {d.results && (
            <Sheet title={`Results: ${d.results.exam}`} intro={`Average ${percent(d.results.average)}, ${percent(d.results.pass_percent)} passed`} actions={<TextLink to={`/app/exams/${d.results.id}?tab=results`} className="text-xs">See all results</TextLink>}>
              <div className="grid gap-x-8 sm:grid-cols-2">
                <div><h3 className="px-4 pt-1 pb-2 text-sm">By section</h3><Bars label="Average by section" max={100} format={percent} rows={d.results.sections.map((s: Row) => ({ label: s.section, value: s.average, note: `${percent(s.pass_percent)} passed` }))} /></div>
                <div><h3 className="px-4 pt-1 pb-2 text-sm">Weakest subjects first</h3><Bars label="Average by subject" max={100} format={percent} rows={d.results.subjects.slice(0, 7).map((s: Row) => ({ label: s.subject, value: s.average }))} /></div>
              </div>
            </Sheet>
          )}
          {d.attendance_trend?.length > 1 && <Sheet title="Attendance over 45 days"><TimeChart label="Attendance percentage" data={d.attendance_trend.map((t: Row) => ({ x: t.date, value: t.percent }))} series={[{ key: "value", label: "Present" }]} format={percent} to={100} limit={{ value: 75, label: "75% minimum" }} /></Sheet>}
          {d.fees && <Sheet title="Finances"><Figures items={[{ label: "Collected this year", value: moneyShort(d.fees.collected_paise), detail: `of ${moneyShort(d.fees.billed_paise)} billed` }, { label: "Overdue", value: moneyShort(d.fees.overdue_paise), detail: plural(d.fees.overdue_students, "student") }, { label: "Concessions given", value: moneyShort(d.fees.concession_paise) }]} /></Sheet>}
        </Page>
      )}
    </Load>
  );
}

/** Minutes since midnight in India, to mark the lesson happening now. */
const nowTime = () => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }).format(new Date());

export function Lessons({ rows, showSection = true }: { rows: Row[]; showSection?: boolean }) {
  const now = nowTime();
  return (
    <ol className="divide-y divide-rule">
      {rows.map((l) => {
        const current = l.starts_at <= now && now < l.ends_at;
        const over = l.ends_at <= now;
        return (
          <li key={`${l.id}${l.section_id}`} className={cx("flex items-center gap-4 px-4 py-2.5", current && "bg-brand-wash", over && "text-soft")}>
            <span className="w-20 flex-none tabular-nums">{time(l.starts_at)}</span>
            <span aria-hidden className="size-2.5 flex-none rounded-[2px]" style={{ background: l.color }} />
            <span className="min-w-0 flex-1">
              <span className={cx("block truncate", !over && "font-medium")}>{l.subject}{showSection && `, ${l.section}`}</span>
              <span className="block truncate text-xs text-soft">{[l.period, l.room, !showSection && (l.substitute ?? l.teacher)].filter(Boolean).join(", ")}</span>
            </span>
            {l.is_substitution && <Tag tone="note">Cover</Tag>}
            {current && <Tag tone="good">Now</Tag>}
          </li>
        );
      })}
    </ol>
  );
}

function Todo({ title, children, show }: { title: string; children: ReactNode; show: boolean }) {
  return show ? <Sheet title={title}>{children}</Sheet> : null;
}

const RowLink = ({ to, main, detail, right }: { to: string; main: ReactNode; detail?: ReactNode; right?: ReactNode }) => (
  <li><Link to={to} className="flex items-center gap-3 px-4 py-2.5 no-underline hover:bg-canvas"><span className="min-w-0 flex-1"><span className="block truncate font-medium">{main}</span>{detail && <span className="block truncate text-xs text-soft">{detail}</span>}</span>{right}</Link></li>
);

function TeacherHome() {
  const { user } = useMe();
  const query = useApi("/dashboard", undefined, { every: 60_000 });
  return (
    <Load query={query} rows={7}>
      {(d) => (
        <Page title={`Good ${Number(nowTime().slice(0, 2)) < 12 ? "morning" : Number(nowTime().slice(0, 2)) < 17 ? "afternoon" : "evening"}, ${user.name.split(" ")[0]}`} intro={intro()} aside={<>
          <Todo title="Questions from students" show={d.doubts?.length > 0}><ul className="divide-y divide-rule">{d.doubts?.map((q: Row) => <RowLink key={q.id} to={`/app/courses/${q.course_id}?tab=discussions&thread=${q.id}`} main={q.title} detail={q.author} />)}</ul></Todo>
          <Todo title="Leave requests" show={d.leave_requests?.length > 0}><ul className="divide-y divide-rule">{d.leave_requests?.map((l: Row) => <RowLink key={l.id} to="/app/attendance?tab=leave" main={l.student} detail={`${date(l.from_date)} to ${date(l.to_date)}. ${l.reason}`} />)}</ul></Todo>
          <Agenda rows={d.agenda} />
        </>}>
          {d.to_mark?.map((s: Row) => (
            <div key={s.section_id} className="flex flex-wrap items-center gap-x-5 gap-y-3 rounded-lg bg-brand px-5 py-4 text-(--on-school,#fff)">
              <CalendarCheck aria-hidden size={30} className="flex-none" />
              <div className="min-w-0 flex-1"><p className="text-lg font-semibold">{s.section} hasn't been marked</p><p>Everyone starts present. Tap only the students who are away.</p></div>
              <LinkButton to={`/app/attendance/mark?section=${s.section_id}`} className="max-sm:w-full">Mark attendance</LinkButton>
            </div>
          ))}
          <Sheet title="Your lessons today" intro={d.marked?.length ? `Attendance done for ${d.marked.join(", ")}` : undefined} actions={<TextLink to="/app/timetable" className="text-xs">Full timetable</TextLink>}>
            {d.lessons.length ? <Lessons rows={d.lessons} /> : <Empty title={d.school_open === false ? "The school is closed today" : "No lessons today"} />}
          </Sheet>
          <Todo title="Work to grade" show={d.to_grade?.length + d.quizzes_to_grade?.length > 0}>
            <ul className="divide-y divide-rule">
              {d.to_grade?.map((a: Row) => <RowLink key={a.id} to={`/app/assignments/${a.id}`} main={a.title} right={<Tag tone="warn" icon={false}>{plural(a.count, "submission")}</Tag>} />)}
              {d.quizzes_to_grade?.map((q: Row) => <RowLink key={q.id} to={`/app/quizzes/${q.id}?tab=results`} main={q.title} detail="Written answers" right={<Tag tone="warn" icon={false}>{plural(q.count, "attempt")}</Tag>} />)}
            </ul>
          </Todo>
          <Todo title="Marks to enter" show={d.mark_sheets?.length > 0}>
            <ul className="divide-y divide-rule">{d.mark_sheets?.map((m: Row) => <RowLink key={m.id} to={`/app/exams/marks/${m.id}`} main={`${m.section}, ${m.subject}`} detail={`${m.exam}. ${plural(m.entered, "student")} entered`} right={<Status value={m.status} label={m.status === "pending" ? "Not started" : undefined} />} />)}</ul>
          </Todo>
        </Page>
      )}
    </Load>
  );
}

export function FindAccount() {
  const navigate = useNavigate();
  const [id, setId] = useState("");
  return (
    <div className="flex flex-wrap items-end gap-2 px-4 pt-1 pb-4">
      <label className="min-w-60 flex-1 font-medium">
        <span className="mb-1 block">Student</span>
        <Lookup table="students" value={id} onChange={(next) => { setId(next); if (next) navigate(`/app/fees/students/${next}`); }} placeholder="Name or admission number" />
      </label>
      <Button look="primary" disabled={!id} onClick={() => navigate(`/app/fees/students/${id}`)}>Open account</Button>
    </div>
  );
}

function AccountsHome() {
  const query = useApi("/dashboard", undefined, { every: 60_000 });
  return (
    <Load query={query} rows={7}>
      {(d) => !d.fees ? <Page title="Accounts"><Empty title="Set up the academic year first" /></Page> : (
        <Page title="Accounts" intro={intro()} aside={<>
          <Sheet title="Received today">
            <p className="px-4 text-2xl font-semibold">{money(d.fees.today_paise)}</p>
            {d.today_by_mode.length ? <ul className="px-4 pt-2 pb-3">{d.today_by_mode.map((m: Row) => <li key={m.mode} className="flex justify-between py-1"><span>{payMode(m.mode)} <span className="text-soft">({m.count})</span></span><span className="tabular-nums">{money(m.amount_paise)}</span></li>)}</ul> : <p className="px-4 pb-4 text-soft">No payments yet today.</p>}
          </Sheet>
          <Sheet title="With the principal"><Figures items={[{ label: "Refunds", value: count(d.refunds_waiting), to: "/app/fees/approvals" }, { label: "Concessions", value: count(d.concessions_waiting), to: "/app/fees/approvals" }, { label: "Expenses", value: count(d.expenses_waiting), to: "/app/expenses" }]} /></Sheet>
        </>}>
          <Sheet title="Collect a fee"><FindAccount /></Sheet>
          <Sheet title="Overdue fees" intro={`${money(d.fees.overdue_paise)} from ${plural(d.fees.overdue_students, "student")}`} actions={<LinkButton small to="/app/fees?tab=dues">See who owes</LinkButton>}>
            <Bars label="Overdue by age" format={money} rows={d.aging.map((a: Row) => ({ label: a.label, value: a.amount_paise, note: plural(a.students, "student"), tone: a.label.startsWith("Over") ? "bad" : undefined }))} />
          </Sheet>
          <Sheet title="Received in the last 30 days" intro={`${money(d.fees.month_paise)} so far this month`}>
            <TimeChart label="Fees received each day" shape="column" data={d.collection.map((c: Row) => ({ x: c.date, amount: c.amount_paise }))} series={[{ key: "amount", label: "Received" }]} format={money} axis={moneyShort} />
          </Sheet>
        </Page>
      )}
    </Load>
  );
}

function HrHome() {
  const query = useApi("/dashboard");
  return (
    <Load query={query} rows={7}>
      {(d) => (
        <Page title="People" intro={intro()} actions={<LinkButton to="/app/hr/attendance" look="primary">Mark staff attendance</LinkButton>} aside={<>
          {d.payroll && <Sheet title="Latest payroll" actions={<TextLink to="/app/payroll" className="text-xs">Open payroll</TextLink>}><Figures items={[{ label: monthYear(d.payroll.month), value: moneyShort(d.payroll.net_paise), detail: <Status value={d.payroll.status} /> }]} /></Sheet>}
          <Sheet title="Joined recently">{d.joiners.length ? <ul className="px-4 pb-3">{d.joiners.map((j: Row) => <li key={j.id} className="flex justify-between py-1"><TextLink to={`/app/staff/${j.id}`}>{j.name}</TextLink><span className="text-soft">{dayMonth(j.joined_on)}</span></li>)}</ul> : <p className="px-4 pb-4 text-soft">Nobody in the last 60 days.</p>}</Sheet>
        </>}>
          <Sheet title="Leave to decide" actions={<TextLink to="/app/hr/leave" className="text-xs">All requests</TextLink>}>
            {d.leave_waiting.length ? <ul className="divide-y divide-rule">{d.leave_waiting.map((l: Row) => <RowLink key={l.id} to="/app/hr/leave" main={l.employee} detail={`${date(l.from_date)} to ${date(l.to_date)}. ${l.reason}`} right={<span className="text-soft">{plural(l.days, "day")}</span>} />)}</ul> : <p className="px-4 pb-4 text-soft">No requests are waiting.</p>}
          </Sheet>
          <Sheet title="Staff today">
            <Figures items={[{ label: "On the rolls", value: count(d.staff.total) }, { label: "Present", value: d.staff.marked ? count(d.staff.present) : "–", detail: d.staff.marked ? undefined : "Not marked yet" }, { label: "Away", value: count(d.staff.away.length), detail: d.staff.away.slice(0, 3).join(", ") }]} />
            {Object.keys(d.types).length > 1 && <Split label="Staff by contract" parts={Object.entries(d.types).map(([k, v]) => ({ label: words(k), value: v as number }))} />}
          </Sheet>
          <Sheet title="Leave coming up">{d.leave_upcoming.length ? <ul className="divide-y divide-rule">{d.leave_upcoming.map((l: Row) => <li key={l.id} className="flex justify-between gap-3 px-4 py-2.5"><span>{l.employee}</span><span className="text-soft">{dayMonth(l.from_date)} to {dayMonth(l.to_date)}</span></li>)}</ul> : <p className="px-4 pb-4 text-soft">No approved leave ahead.</p>}</Sheet>
        </Page>
      )}
    </Load>
  );
}

const SHEET_STATES: [string, string, string][] = [["pending", "Not started", "var(--color-line)"], ["in_progress", "Being entered", "var(--color-chart-2)"], ["returned", "Returned", "var(--color-bad)"], ["submitted", "To verify", "var(--color-chart-3)"], ["verified", "Verified", "var(--color-chart-1)"]];
export const SheetProgress = ({ counts }: { counts: Record<string, number> }) => <Split label="Mark sheets" parts={SHEET_STATES.map(([key, label, color]) => ({ label, value: counts[key] ?? 0, color }))} />;

function ExamsHome() {
  const query = useApi("/dashboard");
  return (
    <Load query={query} rows={7}>
      {(d) => (
        <Page title="Examination desk" intro={intro()} actions={<LinkButton to="/app/exams?new=1" look="primary">New examination</LinkButton>} aside={<>
          <Sheet title="Examinations this year">{d.exams.length ? <ul className="divide-y divide-rule">{d.exams.map((e: Row) => <RowLink key={e.id} to={`/app/exams/${e.id}`} main={e.name} detail={e.starts_on ? `From ${date(e.starts_on)}` : "Not scheduled"} right={<Status value={e.status} />} />)}</ul> : <Empty title="No examinations yet" />}</Sheet>
          {d.rechecks > 0 && <Sheet title="Recheck requests"><Figures items={[{ label: "Waiting", value: count(d.rechecks), to: "/app/exams/rechecks" }]} /></Sheet>}
        </>}>
          <Sheet title="Marks entry" intro={Object.keys(d.sheets).length ? undefined : "No examination is open for marks right now."}>{Object.keys(d.sheets).length > 0 && <SheetProgress counts={d.sheets} />}</Sheet>
          <Todo title="Ready to verify" show={d.to_verify?.length > 0}><ul className="divide-y divide-rule">{d.to_verify?.map((m: Row) => <RowLink key={m.id} to={`/app/exams/marks/${m.id}`} main={`${m.section}, ${m.subject}`} detail={`${m.exam}, by ${m.evaluator ?? "no evaluator"}`} />)}</ul></Todo>
          <Todo title="Waiting for teachers" show={d.late?.length > 0}><ul className="divide-y divide-rule">{d.late?.map((m: Row) => <RowLink key={m.id} to={`/app/exams/marks/${m.id}`} main={`${m.section}, ${m.subject}`} detail={m.evaluator ?? "No teacher assigned"} right={<Status value={m.status} label={m.status === "pending" ? "Not started" : undefined} />} />)}</ul></Todo>
          {d.results && <Sheet title={`Latest results: ${d.results.exam}`} actions={<TextLink to={`/app/exams/${d.results.id}?tab=results`} className="text-xs">Open</TextLink>}><Bars label="Average by subject" max={100} format={percent} rows={d.results.subjects.map((s: Row) => ({ label: s.subject, value: s.average, note: `${percent(s.pass_percent)} passed` }))} /></Sheet>}
        </Page>
      )}
    </Load>
  );
}
