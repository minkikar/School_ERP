import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { clock, count, date, dayMonth, longDate, percent, plural, today, weekday, words } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Load, Notice, Person, Status, Tag, cx } from "../ui/basic";
import { TimeChart } from "../ui/charts";
import { Modal, useConfirm } from "../ui/feedback";
import { Form, Input } from "../ui/form";
import { Check, DownloadSimple, X } from "../ui/icons";
import { Menu, Page, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { MARKS, MARK_LOOK } from "./attendance-view";
import { SectionSelect, useSection } from "./pickers";

export default function Attendance() {
  const { can } = useSession();
  const waiting = useApi<Row[]>("/attendance/leave");
  const corrections = useApi<Row[]>(can("attendance.approve") ? "/attendance/corrections" : null);
  return (
    <Page title="Attendance" intro={longDate(today())}>
      <Tabbed tabs={[
        { key: "today", label: "Sections", content: () => <Day /> },
        { key: "register", label: "Month register", content: () => <MonthRegister /> },
        { key: "leave", label: "Leave requests", count: waiting.data?.length, content: () => <LeaveRequests /> },
        { key: "corrections", label: "Corrections", count: corrections.data?.length, hidden: !can("attendance.approve"), content: () => <Corrections /> },
        { key: "shortage", label: "Low attendance", content: () => <Shortage /> },
        { key: "trend", label: "Trend", content: () => <Trend /> },
      ]} />
    </Page>
  );
}

function Day() {
  const [{ on }, set] = useFilters({ on: today() });
  const query = useApi<Row[]>("/attendance/day", { on });
  return (
    <>
      <Toolbar><label className="flex items-center gap-2">Date <input type="date" className="control !w-auto" value={on} max={today()} onChange={(event) => set({ on: event.target.value })} /></label></Toolbar>
      <DataTable
        label="Attendance by section" rows={query.data} error={query.error} retry={() => void query.refetch()} keyOf={(r) => r.section_id} to={(r) => `/app/attendance/mark?section=${r.section_id}&date=${on}`}
        columns={[
          { key: "section", label: "Section" },
          { key: "marked", label: "Register", render: (r) => (r.marked ? <Tag tone="good">Marked</Tag> : <Tag tone="warn">Not marked</Tag>) },
          { key: "present", label: "Present", num: true, render: (r) => (r.marked ? `${count(r.present)} of ${count(r.students)}` : null) },
          { key: "absent", label: "Absent", num: true, render: (r) => (r.marked ? count(r.absent) : null) },
          { key: "late", label: "Late", num: true, minor: true, render: (r) => (r.marked ? count(r.late) : null) },
          { key: "leave", label: "On leave", num: true, minor: true, render: (r) => (r.marked ? count(r.leave) : null) },
          { key: "class_teacher", label: "Class teacher", minor: true },
        ]}
        empty={<Empty title="No sections to show">You'll see the sections you teach here once they are assigned.</Empty>}
      />
    </>
  );
}

const startOf = (s: Row) => s.status ?? (s.on_leave ? "leave" : "present");

/** Made for one hand on a phone: everyone starts present, a tap marks someone absent. */
export function MarkAttendance() {
  const [search, setSearch] = useSearchParams();
  const navigate = useNavigate();
  const section = search.get("section") ?? "";
  const on = search.get("date") ?? today();
  const sheet = useApi(section ? "/attendance/sheet" : null, { section_id: section, on });
  const draftKey = `satrika-attendance:${section}:${on}`;
  const [marks, setMarks] = useState<Record<string, string>>({});
  const [asking, setAsking] = useState<Row | null>(null);
  const students: Row[] = sheet.data?.students ?? [];

  // Unsaved marks survive a dropped connection or a closed browser.
  useEffect(() => setMarks(JSON.parse(localStorage.getItem(draftKey) ?? "{}")), [draftKey]);
  const set = (id: string, status: string) => {
    const next = { ...marks, [id]: status };
    setMarks(next);
    localStorage.setItem(draftKey, JSON.stringify(next));
  };
  const of = (s: Row) => marks[s.id] ?? startOf(s);
  const totals = useMemo(() => MARKS.map(([value, label]) => [label, students.filter((s) => of(s) === value).length] as const).filter(([, n]) => n), [students, marks]);
  const save = useAction(
    () => api.post("/attendance/sheet", { section_id: section, date: on, marks: students.map((s) => ({ student_id: s.id, status: of(s) })) }),
    { done: `Attendance saved for ${sheet.data?.section}`, onDone: () => { localStorage.removeItem(draftKey); setMarks({}); navigate("/app"); } },
  );
  const ask = useAction((values: Row) => api.post("/attendance/corrections", { ...values, record_id: asking?.record_id }), { done: "Correction sent for approval", onDone: () => setAsking(null), quiet: true });
  const go = (change: Row) => setSearch({ section, date: on, ...change }, { replace: true });

  return (
    <Page title={sheet.data?.section ? `${sheet.data.section}, ${dayMonth(on)}` : "Mark attendance"} back={{ to: "/app/attendance", label: "Attendance" }} intro={sheet.data?.marked ? `Marked at ${clock(sheet.data.marked_at)}. ${sheet.data.editable ? "You can still change it." : ""}` : sheet.data ? "Tap the students who are away." : undefined}>
      <section className="hang max-w-2xl bg-paper">
        <Toolbar>
          <SectionSelect value={section} onChange={(value) => go({ section: value })} />
          <input type="date" aria-label="Date" className="control !w-auto" value={on} max={today()} onChange={(event) => go({ date: event.target.value })} />
        </Toolbar>
        {!section ? <Empty title="Choose a section to begin" /> : (
          <Load query={sheet}>
            {(d) => (
              <>
                {!d.editable && <div className="p-4"><Notice tone="warn" title={d.reason ?? "This register is closed"}>{d.can_request_correction && "If something is wrong, use “Correct” beside the student. The principal approves it."}</Notice></div>}
                {!students.length ? <Empty title="This section has no students" /> : (
                  <ul className="divide-y divide-rule">
                    {students.map((s) => {
                      const status = of(s);
                      return (
                        <li key={s.id} className={cx("flex items-stretch transition-colors", status === "absent" && "bg-bad-wash")}>
                          <button type="button" disabled={!d.editable} aria-pressed={status === "absent"} aria-label={`${s.full_name}, roll number ${s.roll_no ?? "none"}: ${words(status)}. Press to mark ${status === "present" ? "absent" : "present"}`} onClick={() => set(s.id, status === "present" ? "absent" : "present")} className="flex min-h-14 min-w-0 flex-1 items-center gap-3 py-2 pl-4 text-left disabled:cursor-default">
                            <span className="w-7 flex-none text-right text-soft tabular-nums">{s.roll_no}</span>
                            <span className="min-w-0 flex-1"><span className="block truncate text-base font-medium">{s.full_name}</span>{s.on_leave && <span className="block text-xs text-note">Leave approved</span>}</span>
                            <span className={cx("inline-flex min-w-24 flex-none items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 font-semibold", MARK_LOOK[status])}>
                              {status === "present" ? <Check aria-hidden size={16} weight="bold" /> : status === "absent" ? <X aria-hidden size={16} weight="bold" /> : null}
                              {MARKS.find(([value]) => value === status)?.[1]}
                            </span>
                          </button>
                          <span className="flex flex-none items-center pr-2 pl-1">
                            {d.editable ? <Menu label={`Other marks for ${s.full_name}`} items={MARKS.filter(([value]) => value !== status).map(([value, label]) => ({ label, onSelect: () => set(s.id, value) }))} />
                              : d.can_request_correction && s.record_id && <Button small look="quiet" onClick={() => setAsking(s)}>Correct</Button>}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
                {d.editable && students.length > 0 && (
                  <div className="sticky bottom-[3.6rem] flex items-center justify-between gap-3 border-t-2 border-ink bg-paper px-4 py-3 lg:bottom-0">
                    <p aria-live="polite" className="tabular-nums">{totals.map(([label, n]) => `${n} ${label.toLowerCase()}`).join(", ")}</p>
                    <Button look="primary" busy={save.isPending} onClick={() => save.mutate()}>{d.marked ? "Save changes" : "Save attendance"}</Button>
                  </div>
                )}
              </>
            )}
          </Load>
        )}
      </section>
      <Modal open={asking !== null} onClose={() => setAsking(null)} title={`Correct ${asking?.full_name}`}>
        <Form fields={[{ name: "new_status", label: "It should be", kind: "choice", required: true, choices: MARKS.filter(([value]) => value !== asking?.status).map(([value, label]) => [value, label]) }, { name: "reason", label: "Reason", kind: "long_text", required: true, max_length: 300 }]} submit="Send for approval" onCancel={() => setAsking(null)} onSubmit={(v) => ask.mutateAsync(v)} />
      </Modal>
    </Page>
  );
}

const LETTER = Object.fromEntries(MARKS.map(([value, , letter]) => [value, letter]));

function MonthRegister() {
  const [{ section: picked, month }, set] = useFilters({ section: "", month: today().slice(0, 7) });
  const section = useSection(picked);
  const query = useApi(section ? "/attendance/register" : null, { section_id: section, month: `${month}-01` });
  const file = (format: string) => void openFile("/attendance/register/export", { section_id: section, month: `${month}-01`, format });
  return (
    <>
      <Toolbar>
        <SectionSelect value={section} onChange={(value) => set({ section: value })} />
        <input type="month" aria-label="Month" className="control !w-auto" value={month} max={today().slice(0, 7)} onChange={(event) => set({ month: event.target.value })} />
        {section && <span className="ml-auto flex gap-2"><Button icon={<DownloadSimple size={17} />} onClick={() => file("xlsx")}>Excel</Button><Button onClick={() => file("csv")}>CSV</Button></span>}
      </Toolbar>
      {!section ? <Empty title="Choose a section">The register shows every working day of the month.</Empty> : (
        <Load query={query}>
          {(d) => (
            <div className="overflow-x-auto">
              <table className="grid-table text-xs" aria-label="Month register">
                <thead><tr><th className="left-0 z-2 !px-3">Student</th>{d.days.map((day: string) => <th key={day} className="!px-0 !text-center"><span className="block">{weekday(day)[0]}</span><span className="block tabular-nums">{Number(day.slice(8))}</span></th>)}<th className="num">Present</th></tr></thead>
                <tbody>
                  {d.students.map((s: Row) => (
                    <tr key={s.id}>
                      <th scope="row" className="sticky left-0 z-1 max-w-44 truncate border-b border-rule bg-paper px-3 py-1.5 text-left text-sm font-medium"><Link to={`/app/students/${s.id}?tab=attendance`} className="no-underline">{s.roll_no}. {s.full_name}</Link></th>
                      {d.days.map((day: string) => {
                        const mark = s.marks[day];
                        return <td key={day} className="!px-0.5 !py-1 text-center">{mark ? <span title={words(mark)} className={cx("inline-flex size-6 items-center justify-center rounded-sm font-semibold", mark === "present" ? "text-soft" : MARK_LOOK[mark])}>{LETTER[mark]}</span> : <span className="text-line">·</span>}</td>;
                      })}
                      <td className={cx("num font-semibold", s.summary.percent !== null && s.summary.percent < 75 && "text-bad")}>{percent(s.summary.percent)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Load>
      )}
    </>
  );
}

function LeaveRequests() {
  const { can } = useSession();
  const query = useApi<Row[]>("/attendance/leave");
  const decide = useAction(({ id, approve }: Row) => api.post(`/attendance/leave/${id}/decide`, { approve, note: "" }), { done: (_, v) => (v.approve ? "Leave approved" : "Leave declined") });
  return (
    <DataTable
      label="Leave requests" rows={query.data} error={query.error} columns={[
        { key: "student", label: "Student", render: (r) => <Person name={r.student} detail={r.section} /> },
        { key: "from_date", label: "Dates", render: (r) => `${dayMonth(r.from_date)} to ${date(r.to_date)}` },
        { key: "reason", label: "Reason" },
      ]}
      actions={can("attendance.mark", "attendance.approve") ? (r) => <span className="flex gap-1.5"><Button small look="primary" onClick={() => decide.mutate({ id: r.id, approve: true })}>Approve</Button><Button small onClick={() => decide.mutate({ id: r.id, approve: false })}>Decline</Button></span> : undefined}
      empty={<Empty title="No leave requests are waiting">Parents ask for leave from their own portal. Approved days are filled in on the register for you.</Empty>}
    />
  );
}

function Corrections() {
  const query = useApi<Row[]>("/attendance/corrections");
  const confirm = useConfirm();
  const decide = useAction(({ id, approve }: Row) => api.post(`/attendance/corrections/${id}/decide`, { approve, note: "" }), { done: (_, v) => (v.approve ? "Register corrected" : "Correction declined") });
  return (
    <DataTable
      label="Corrections" rows={query.data} error={query.error} columns={[
        { key: "student", label: "Student", render: (r) => <Person name={r.student} detail={r.section} /> },
        { key: "date", label: "Date", render: (r) => date(r.date) },
        { key: "change", label: "Change", render: (r) => <span className="inline-flex flex-wrap items-center gap-1.5"><Status value={r.old_status} /> to <Status value={r.new_status} /></span> },
        { key: "reason", label: "Reason" }, { key: "requested_by", label: "Asked by", minor: true, render: (r) => r.requester ?? r.requested_by_name ?? "–" },
      ]}
      actions={(r) => <span className="flex gap-1.5"><Button small look="primary" onClick={async () => (await confirm({ title: `Correct ${r.student}'s attendance?`, body: `${date(r.date)} changes to ${words(r.new_status).toLowerCase()}. The change is kept in the audit log.`, action: "Correct it" })) && decide.mutate({ id: r.id, approve: true })}>Approve</Button><Button small onClick={() => decide.mutate({ id: r.id, approve: false })}>Decline</Button></span>}
      empty={<Empty title="No corrections are waiting">Teachers ask for a correction when a register has already closed.</Empty>}
    />
  );
}

function Shortage() {
  const [{ below }, set] = useFilters({ below: "75" });
  const query = useApi<Row[]>("/attendance/shortage", { below });
  return (
    <>
      <Toolbar><label className="flex items-center gap-2">Attendance below <Input type="number" min={1} max={100} className="!w-20" value={below} onChange={(event) => set({ below: event.target.value || "75" })} /> percent</label></Toolbar>
      <DataTable label="Low attendance" rows={query.data} error={query.error} to={(r) => `/app/students/${r.id}?tab=attendance`} columns={[
        { key: "name", label: "Student", render: (r) => <Person name={r.name} detail={r.section} /> }, { key: "percent", label: "Attendance", num: true, render: (r) => <span className="font-semibold">{percent(r.percent)}</span> },
        { key: "absent", label: "Days absent", num: true }, { key: "days", label: "Days marked", num: true, minor: true },
      ]} empty={<Empty title={`Nobody is below ${below}%`} />} />
    </>
  );
}

function Trend() {
  const [{ days }, set] = useFilters({ days: "60" });
  const query = useApi<Row[]>("/attendance/trend", { days });
  return (
    <>
      <Toolbar><div role="group" aria-label="Period" className="flex gap-1">{["30", "60", "120"].map((n) => <Button key={n} small look={days === n ? "primary" : "quiet"} aria-pressed={days === n} onClick={() => set({ days: n })}>{plural(Number(n), "day")}</Button>)}</div></Toolbar>
      <div className="pt-4"><Load query={query}>{(rows) => <TimeChart label="Attendance percentage" height={280} data={rows.map((r) => ({ x: r.date, value: r.percent }))} series={[{ key: "value", label: "Present" }]} format={percent} to={100} />}</Load></div>
    </>
  );
}

/** Kept at its own address because notifications link to it. */
export function Redirected({ tab }: { tab: string }) {
  const navigate = useNavigate();
  useEffect(() => void navigate(`/app/attendance?tab=${tab}`, { replace: true }), [navigate, tab]);
  return null;
}

