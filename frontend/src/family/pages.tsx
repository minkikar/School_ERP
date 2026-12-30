import { useState } from "react";
import { type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { clock, count, date, dateTime, dayMonth, money, payMode, percent, plural, time, today, weekday, words } from "../lib/format";
import { useMe } from "../lib/session";
import { Button, Empty, Facts, Figures, LinkButton, Load, Notice, Person, Status, Tag, TextLink } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Form, SearchBox, Tick } from "../ui/form";
import { Printer } from "../ui/icons";
import { Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { FileLinks } from "../staff/attachments";
import { AttendanceMonths } from "../staff/attendance-view";
import { CalendarList } from "../staff/academics";
import { Lessons } from "../staff/home";
import { Results } from "../staff/students";
import { WeekGrid } from "../staff/timetable";
import { CourseGrades, DueTag, Upcoming } from "../learn/index";
import { useChild } from "./child";

const first = (name: string) => name.split(" ")[0];

const TODAY: Record<string, { title: (n: string) => string; tone: "good" | "bad" | "warn" | "note" }> = {
  present: { title: (n) => `${n} is at school`, tone: "good" }, absent: { title: (n) => `${n} was marked absent today`, tone: "bad" }, late: { title: (n) => `${n} came late today`, tone: "warn" }, half_day: { title: (n) => `${n} is in for half the day`, tone: "warn" }, leave: { title: (n) => `${n} is on leave today`, tone: "note" },
};

/** What a parent opens the app for: is my child at school, is anything due, how are they doing. */
export default function FamilyHome() {
  const child = useChild();
  const query = useApi(`/family/${child.id}/home`, undefined, { every: 60_000 });
  const notices = useApi<Row[]>("/notices");
  const unread = notices.data?.filter((n) => !n.read) ?? [];
  const name = first(child.name);
  return (
    <Load query={query} rows={7}>
      {(h) => (
        <Page title={h.today ? TODAY[h.today].title(name) : name} intro={h.today ? [child.section, child.roll_no && `roll no. ${child.roll_no}`].filter(Boolean).join(", ") : h.lessons.length ? "Attendance hasn't been marked yet today." : "No school today."} aside={<>
          <Sheet title="Classes today" actions={<TextLink to="/family/timetable" className="text-xs">Full week</TextLink>}>{h.lessons.length ? <Lessons rows={h.lessons} showSection={false} /> : <p className="px-4 pb-4 text-soft">No classes today.</p>}</Sheet>
          <Sheet title="Coming up"><Upcoming rows={h.upcoming} base="/family" /></Sheet>
        </>}>
          {h.today === "absent" && <Notice tone="bad" title="Didn't expect this?" action={<LinkButton small to="/family/messages">Write to the class teacher</LinkButton>}>Please tell the school if {name} should be there.</Notice>}
          {h.fees.due_paise > 0 && h.fees.next && (
            <section className="hang flex flex-wrap items-center gap-x-6 gap-y-3 bg-paper px-4 py-4">
              <div className="min-w-0 flex-1"><p className="text-soft">{h.fees.overdue_paise > 0 ? <span className="font-medium text-bad">{money(h.fees.overdue_paise)} is overdue</span> : `${h.fees.next.title}, due ${date(h.fees.next.due_on)}`}</p><p className="text-2xl font-semibold">{money(h.fees.overdue_paise || h.fees.next.amount_paise)}</p></div>
              <LinkButton look="primary" to="/family/fees" className="max-sm:w-full">See and pay fees</LinkButton>
            </section>
          )}
          {unread.length > 0 && <Sheet title="New from the school"><ul className="divide-y divide-rule">{unread.slice(0, 3).map((n) => <li key={n.id} className="flex items-baseline justify-between gap-3 px-4 py-2.5"><TextLink to="/family/notices">{n.title}</TextLink><span className="flex-none text-xs text-soft">{date(n.published_at)}</span></li>)}</ul></Sheet>}
          <Sheet title="This year"><Figures items={[
            { label: "Attendance", value: percent(h.attendance?.percent), detail: h.attendance ? `${plural(h.attendance.absent, "day")} absent` : undefined, to: "/family/attendance" },
            ...(h.latest_result ? [{ label: h.latest_result.exam, value: percent(h.latest_result.percent), detail: `Grade ${h.latest_result.grade}`, to: "/family/results" }] : []),
            { label: "Homework to do", value: count(h.homework.to_do), detail: h.homework.missing ? <span className="font-medium text-bad">{h.homework.missing} late</span> : "Nothing late", to: "/family/homework" },
          ]} /></Sheet>
        </Page>
      )}
    </Load>
  );
}

export function Attendance() {
  const child = useChild();
  const { portal } = useMe();
  const query = useApi(`/family/${child.id}/attendance`);
  const [asking, setAsking] = useState(false);
  const ask = useAction((v: Row) => api.post(`/family/${child.id}/leave`, v), { done: "Leave request sent to the class teacher", onDone: () => setAsking(false), quiet: true });
  const cancel = useAction((id: string) => api.post(`/family/${child.id}/leave/${id}/cancel`), { done: "Request cancelled" });
  return (
    <Page title="Attendance" intro={portal === "parent" ? child.name : undefined} actions={portal === "parent" && <Button look="primary" onClick={() => setAsking(true)}>Ask for leave</Button>}>
      <Load query={query} rows={7}>
        {(d) => (
          <>
            {d.leaves.length > 0 && <Sheet title="Leave requests"><ul className="divide-y divide-rule">{d.leaves.map((l: Row) => <li key={l.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5"><span className="min-w-0 flex-1"><span className="font-medium">{dayMonth(l.from_date)} to {date(l.to_date)}</span><span className="block text-soft">{l.reason}</span></span><Status value={l.status} />{portal === "parent" && l.status === "pending" && <Button small onClick={() => cancel.mutate(l.id)}>Cancel</Button>}</li>)}</ul></Sheet>}
            <Sheet><AttendanceMonths data={d} /></Sheet>
          </>
        )}
      </Load>
      <Drawer open={asking} onClose={() => setAsking(false)} title={`Leave for ${first(child.name)}`}><Form fields={[{ name: "from_date", label: "From", kind: "date", required: true, default: today() }, { name: "to_date", label: "To", kind: "date", required: true, default: today() }, { name: "reason", label: "Reason", kind: "long_text", required: true, max_length: 300 }]} submit="Send request" onCancel={() => setAsking(false)} onSubmit={(v) => ask.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

export function Timetable() {
  const child = useChild();
  const query = useApi(`/family/${child.id}/timetable`);
  return <Page title="Timetable"><Sheet><Load query={query} rows={8}>{(d) => (d.entries.length ? <WeekGrid periods={d.periods} entries={d.entries} /> : <Empty title="The timetable isn't published yet" />)}</Load></Sheet></Page>;
}

export function Exams() {
  const child = useChild();
  const query = useApi<Row[]>(`/family/${child.id}/exams`);
  return (
    <Page title="Examinations">
      <Load query={query}>{(rows) => {
        const ahead = rows.filter((e) => e.ends_on >= today());
        const past = rows.filter((e) => e.ends_on < today());
        const list = (e: Row) => <Sheet key={e.id} title={e.name} intro={`${dayMonth(e.starts_on)} to ${date(e.ends_on)}`} actions={e.published && <TextLink to="../results">See results</TextLink>}>{e.instructions && e.ends_on >= today() && <p className="max-w-[70ch] px-4 pb-2 text-soft">{e.instructions}</p>}<DataTable compact label={e.name} rows={e.papers} keyOf={(p) => p.subject + p.date} columns={[{ key: "subject", label: "Paper", render: (p) => <span className="font-medium">{p.subject}</span> }, { key: "date", label: "Date", render: (p) => <span className="whitespace-nowrap">{weekday(p.date)}, {dayMonth(p.date)}</span> }, { key: "starts_at", label: "Time", render: (p) => <span className="whitespace-nowrap">{time(p.starts_at)}<span className="block text-xs text-soft">{p.minutes} min</span></span> }, { key: "max_marks", label: "Marks", num: true, minor: true, render: (p) => count(p.max_marks) }]} /></Sheet>;
        return !rows.length ? <Sheet><Empty title="No examinations announced yet" /></Sheet> : <>{ahead.map(list)}{!ahead.length && <Sheet><Empty title="No examination is coming up" /></Sheet>}{past.length > 0 && <details><summary className="py-2 font-medium">Earlier examinations</summary><div className="mt-3 space-y-7">{past.reverse().map(list)}</div></details>}</>;
      }}</Load>
    </Page>
  );
}

export function ResultsPage() {
  const child = useChild();
  const { portal } = useMe();
  const query = useApi(`/family/${child.id}/results`);
  const [asking, setAsking] = useState<{ subject: Row; exam: Row } | null>(null);
  const ask = useAction((v: Row) => api.post(`/family/${child.id}/recheck`, { ...v, paper_id: asking?.subject.paper_id }), { done: "Recheck requested", onDone: () => setAsking(null), quiet: true });
  const recent = (e: Row) => e.published_at && Date.now() - new Date(e.published_at).getTime() < 15 * 86_400_000;
  return (
    <Page title="Results" intro={portal === "parent" ? child.name : undefined}>
      <Sheet><Load query={query} rows={7}>{(d) => <Results data={d} trend={[...d.exams].reverse()} cardPath={(id) => `/family/${child.id}/report-cards/${id}/pdf`} extra={(subject, exam) => (subject.recheck ? <Status value={subject.recheck.status ?? subject.recheck} label="Recheck" /> : portal === "parent" && recent(exam) && subject.paper_id ? <Button small look="quiet" onClick={() => setAsking({ subject, exam })}>Ask for a recheck</Button> : null)} />}</Load></Sheet>
      <Modal open={asking !== null} onClose={() => setAsking(null)} title={asking ? `Recheck ${asking.subject.subject}` : ""}><Form fields={[{ name: "reason", label: "Why should it be checked again?", kind: "long_text", required: true, max_length: 500 }]} submit="Send request" onCancel={() => setAsking(null)} onSubmit={(v) => ask.mutateAsync(v)} /></Modal>
    </Page>
  );
}

export function Homework() {
  const child = useChild();
  const query = useApi<Row[]>(`/family/${child.id}/assignments`);
  const [open, setOpen] = useState<Row | null>(null);
  return (
    <Page title="Homework" intro={child.name}>
      <Sheet><DataTable label="Homework" rows={query.data && [...query.data].reverse()} error={query.error} onRow={setOpen} columns={[{ key: "title", label: "Work", render: (a) => <span className="font-medium">{a.title}<span className="block text-xs font-normal text-soft">{a.subject}, {a.teacher}</span></span> }, { key: "due_at", label: "Due", render: (a) => dateTime(a.due_at) }, { key: "state", label: "Status", render: (a) => <DueTag work={a} /> }]} empty={<Empty title="No homework set yet" />} /></Sheet>
      <Drawer open={open !== null} onClose={() => setOpen(null)} title={open?.title ?? ""}>{open && <div className="space-y-4 px-5 pb-6"><p className="text-soft">{open.subject}, {open.teacher}. Due {dateTime(open.due_at)}.</p><p className="whitespace-pre-line">{open.instructions || "No instructions."}</p><FileLinks files={open.files} />{open.submission ? <div className="border-t border-rule pt-4"><h3 className="mb-1">What was handed in</h3><p className="whitespace-pre-line">{open.submission.body || "Files only."}</p><FileLinks files={open.submission.files} />{open.submission.feedback && <p className="mt-3"><span className="font-medium">Teacher:</span> {open.submission.feedback}</p>}</div> : <Notice tone={open.state === "missing" ? "warn" : "note"}>{open.state === "missing" ? "This hasn't been handed in, and the due date has passed." : "Not handed in yet."}</Notice>}</div>}</Drawer>
    </Page>
  );
}

export function Learning() {
  const child = useChild();
  const query = useApi<Row[]>(`/family/${child.id}/learning`);
  return <Page title="Online learning" intro={`${first(child.name)}'s progress and marks in online courses.`}><Load query={query}>{(rows) => !rows.length ? <Sheet><Empty title="No online courses yet" /></Sheet> : <><Sheet title="Lessons done"><DataTable label="Courses" rows={rows} keyOf={(c) => c.course_id} columns={[{ key: "course", label: "Course" }, { key: "progress", label: "Lessons", num: true, render: (c) => `${c.progress.done} of ${c.progress.total}` }, { key: "total", label: "Grade so far", num: true, render: (c) => (c.total === null ? "–" : `${percent(c.total)} ${c.letter ?? ""}`) }]} /></Sheet><CourseGrades rows={rows} /></>}</Load></Page>;
}

// Fees -----------------------------------------------------------------------------------------------------------------------

export function Fees() {
  const child = useChild();
  const query = useApi(`/family/${child.id}/fees`);
  const [picked, setPicked] = useState<string[] | null>(null);
  const [order, setOrder] = useState<Row | null>(null);
  const [receipt, setReceipt] = useState<Row | null>(null);
  const start = useAction((ids: string[]) => api.post<Row>(`/family/${child.id}/pay`, { invoice_ids: ids }), { onDone: setOrder });
  const settle = useAction((succeed: boolean) => api.post<Row>(`/family/${child.id}/pay/${order?.id}/simulate`, { succeed }), { done: (_, ok) => (ok ? "Simulated payment recorded" : "The simulated payment failed, so nothing changed"), onDone: (r) => { setOrder(null); setPicked(null); if (r.receipt) setReceipt(r.receipt); } });
  return (
    <Page title="Fees" intro={child.name}>
      <Load query={query} rows={7}>
        {(f) => {
          const open: Row[] = f.invoices.filter((i: Row) => i.balance_paise > 0 && i.status !== "cancelled").sort((a: Row, b: Row) => a.due_on.localeCompare(b.due_on));
          const late = open.filter((i) => i.is_overdue);
          const chosen = picked ?? (late.length ? late : open.slice(0, 1)).map((i) => i.id);
          const total = open.filter((i) => chosen.includes(i.id)).reduce((sum, i) => sum + i.balance_paise, 0);
          return (
            <>
              {receipt && <Notice tone="good" title={`Receipt ${receipt.number}`} action={<Button small look="primary" icon={<Printer size={15} />} onClick={() => void openFile(`/family/${child.id}/receipts/${receipt.id}/pdf`)}>Open receipt</Button>}>Marked as simulated. No money moved.</Notice>}
              <Sheet title={open.length ? "To pay" : "Nothing to pay"}>
                {open.length ? (
                  <>
                    <ul className="divide-y divide-rule">{open.map((i) => <li key={i.id}><label className="flex items-start gap-3 px-4 py-3">{f.can_pay && <input type="checkbox" className="tick mt-1" checked={chosen.includes(i.id)} onChange={(event) => setPicked(event.target.checked ? [...chosen, i.id] : chosen.filter((x) => x !== i.id))} />}<span className="min-w-0 flex-1"><span className="block text-base font-medium">{i.title}</span><span className={i.is_overdue ? "font-medium text-bad" : "text-soft"}>{i.is_overdue ? "Was due" : "Due"} {date(i.due_on)}</span><span className="block text-xs text-soft">{i.lines.map((l: Row) => `${l.description} ${money(l.amount_paise - l.concession_paise)}`).join(", ")}</span></span><span className="text-base font-semibold tabular-nums">{money(i.balance_paise)}</span></label></li>)}</ul>
                    {f.can_pay ? <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-4"><p className="text-2xl font-semibold tabular-nums">{money(total)}</p><Button look="primary" className="max-sm:w-full" disabled={!chosen.length} busy={start.isPending} onClick={() => start.mutate(chosen)}>Pay {money(total)}</Button></div> : <p className="border-t border-rule px-4 py-3 text-soft">A parent can pay from their own account.</p>}
                    {f.payments_are_simulated && f.can_pay && <p className="border-t border-rule px-4 py-3 text-soft">This installation has no payment provider, so payments here are simulated and marked that way on the receipt.</p>}
                  </>
                ) : <p className="px-4 pb-4 text-soft">Every invoice is paid. Thank you.</p>}
              </Sheet>
              <Sheet title="Payments"><DataTable label="Payments" rows={f.payments} columns={[{ key: "receipt", label: "Receipt", render: (p) => <span className="font-medium">{p.receipt} {p.is_simulated && <Tag tone="note">Simulated</Tag>}</span> }, { key: "received_on", label: "Date", render: (p) => date(p.received_on) }, { key: "mode", label: "Paid by", render: (p) => payMode(p.mode) }, { key: "amount_paise", label: "Amount", num: true, render: (p) => money(p.amount_paise) }]} actions={(p) => <Button small icon={<Printer size={15} />} onClick={() => void openFile(`/family/${child.id}/receipts/${p.receipt_id}/pdf`)}>Receipt</Button>} empty={<Empty title="No payments yet" />} /></Sheet>
            </>
          );
        }}
      </Load>
      <Modal open={order !== null} onClose={() => setOrder(null)} title="Simulated payment page">{order && <div className="space-y-4 px-5 pb-5"><Notice tone="warn" title="This is not a real payment">It stands in for a payment provider's page, so the school can test the whole flow. Don't enter card or UPI details anywhere.</Notice><p className="text-center text-3xl font-semibold">{money(order.amount_paise)}</p><div className="grid gap-2"><Button look="primary" busy={settle.isPending} onClick={() => settle.mutate(true)}>Simulate success</Button><Button busy={settle.isPending} onClick={() => settle.mutate(false)}>Simulate failure</Button></div></div>}</Modal>
    </Page>
  );
}

// Everything else --------------------------------------------------------------------------------------------------------------

export function TransportPage() {
  const child = useChild();
  const query = useApi<Row | null>(`/family/${child.id}/transport`, undefined, { every: 60_000 });
  return <Page title="School bus" intro={child.name}><Sheet className="max-w-3xl"><Load query={query}>{(t) => !t ? <Empty title={`${first(child.name)} doesn't use school transport`}>Ask the school office if you need a seat.</Empty> : <><Facts items={[["Route", t.route], ["Stop", t.stop], ["Picked up at", time(t.pickup_at)], ["Dropped at", time(t.drop_at)], ["Bus", t.vehicle ? `${t.vehicle}, ${t.registration_no}` : null], ["Driver", t.driver ? <>{t.driver}, <a className="text-brand underline" href={`tel:${t.driver_phone?.replaceAll(" ", "")}`}>{t.driver_phone}</a></> : null]]} />{t.position && <p className="border-t border-rule px-4 py-3 text-soft">Last seen at {clock(t.position.reported_at)}, {Number(t.position.latitude).toFixed(3)}, {Number(t.position.longitude).toFixed(3)}. {t.position.is_simulated && <Tag tone="note">Simulated position</Tag>}</p>}</>}</Load></Sheet></Page>;
}

export function LibraryPage() {
  const child = useChild();
  const [{ q }, set] = useFilters({ q: "" });
  const query = useApi(`/family/${child.id}/library`, { q }, { keep: true });
  const reserve = useAction((id: string) => api.post(`/family/${child.id}/library/${id}/reserve`), { done: "Reserved. You'll be told when it's ready." });
  return (
    <Page title="Library">
      <Load query={query} rows={6}>{(d) => {
        const mine = new Set(d.reservations.map((r: Row) => r.book_id));
        return <Tabbed tabs={[
          { key: "loans", label: "Borrowed", content: () => <DataTable label="Loans" rows={d.loans} columns={[{ key: "title", label: "Book", render: (l) => <span className="font-medium">{l.title}<span className="block text-xs font-normal text-soft">{l.author}</span></span> }, { key: "due_on", label: "Return by", render: (l) => (l.returned_on ? <span className="text-soft">Returned {date(l.returned_on)}</span> : <span>{date(l.due_on)} {l.is_overdue && <Tag tone="bad">Overdue</Tag>}</span>) }, { key: "fine", label: "Fine", num: true, render: (l) => (l.fine_due_paise ? `${money(l.fine_due_paise)}${l.returned_on && l.fine_paid ? ", paid" : ""}` : null) }]} empty={<Empty title="No books borrowed yet" />} /> },
          { key: "find", label: "Find a book", content: () => <><Toolbar><SearchBox className="w-full sm:max-w-sm" label="Title or author" value={q} onChange={(value) => set({ q: value })} /></Toolbar><DataTable label="Books" rows={d.books} columns={[{ key: "title", label: "Book", render: (b) => <span className="font-medium">{b.title}<span className="block text-xs font-normal text-soft">{b.author}</span></span> }, { key: "category", label: "Kind" }, { key: "available", label: "On the shelf", render: (b) => (b.available ? <Tag tone="good">Shelf {b.shelf || "–"}</Tag> : <Tag tone="warn">All borrowed</Tag>) }]} actions={(b) => (mine.has(b.id) ? <Tag tone="note">Reserved</Tag> : !b.available ? <Button small onClick={() => reserve.mutate(b.id)}>Reserve</Button> : null)} empty={<Empty title={q ? "No book matches" : "Search for a title or an author"} />} /></> },
        ]} />;
      }}</Load>
    </Page>
  );
}

export function CalendarPage() {
  const child = useChild();
  const query = useApi<Row[]>(`/family/${child.id}/calendar`);
  return <Page title="Calendar"><Sheet><Load query={query}>{(rows) => <CalendarList rows={rows} />}</Load></Sheet></Page>;
}

export function EventsPage() {
  const child = useChild();
  const { portal } = useMe();
  const query = useApi<Row[]>(`/family/${child.id}/events`);
  const confirm = useConfirm();
  const join = useAction((id: string) => api.post(`/family/${child.id}/events/${id}/join`), { done: `${first(child.name)} is registered` });
  return (
    <Page title="Events">
      <Sheet><Load query={query}>{(rows) => !rows.length ? <Empty title="No events announced yet" /> : <ul className="divide-y divide-rule">{rows.map((e) => { const over = e.ends_at < new Date().toISOString(); return <li key={e.id} className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-4"><div className="min-w-52 flex-1"><h3>{e.title}</h3><p className="text-soft">{dateTime(e.starts_at)}{e.venue && `, ${e.venue}`}</p>{e.description && <p className="max-w-[65ch]">{e.description}</p>}</div>{e.registration ? <Tag tone="good">{e.position ? `${e.position} place` : e.registration === "attended" ? "Took part" : "Registered"}</Tag> : over || !e.registration_open ? <Tag>{over ? "Finished" : "Closed"}</Tag> : e.needs_consent && portal === "student" ? <span className="text-soft">Ask a parent to register you</span> : <Button small look="primary" onClick={async () => (await confirm({ title: `Register ${first(child.name)}?`, body: e.needs_consent ? "By registering you give your consent for your child to take part." : e.title, action: e.needs_consent ? "Give consent and register" : "Register" })) && join.mutate(e.id)}>Register</Button>}</li>; })}</ul>}</Load></Sheet>
    </Page>
  );
}

export function MeetingsPage() {
  const child = useChild();
  const query = useApi<Row[]>(`/family/${child.id}/meetings`);
  const book = useAction((id: string) => api.post(`/family/${child.id}/meetings/${id}/book`), { done: "Time booked" });
  const cancel = useAction((id: string) => api.post(`/family/${child.id}/meetings/${id}/cancel`), { done: "Booking cancelled" });
  return (
    <Page title="Parent-teacher meetings" intro={child.name}>
      <Load query={query}>{(rows) => !rows.length ? <Sheet><Empty title="No meeting is planned">You'll get a message when the school plans one.</Empty></Sheet> : <>{rows.map((m) => <Sheet key={m.id} title={`${m.title}, ${date(m.held_on)}`} intro={m.venue}><ul className="divide-y divide-rule">{m.teachers.map((t: Row) => <li key={t.employee_id} className="px-4 py-3.5"><div className="flex flex-wrap items-center justify-between gap-3"><Person name={t.teacher} detail={t.subjects.join(", ")} />{t.booked && <span className="flex items-center gap-2"><Tag tone="good">{clock(t.booked.starts_at)}</Tag>{m.can_book && <Button small onClick={() => cancel.mutate(t.booked.id)}>Cancel</Button>}</span>}</div>{t.booked?.summary && <p className="mt-2 max-w-[70ch]"><span className="font-medium">Summary:</span> {t.booked.summary}</p>}{!t.booked && m.can_book && (t.free.length ? <div className="mt-2.5 flex flex-wrap gap-1.5">{t.free.map((s: Row) => <Button key={s.id} small disabled={book.isPending} onClick={() => book.mutate(s.id)}>{clock(s.starts_at)}</Button>)}</div> : <p className="mt-1 text-soft">Every time is taken. Write to the teacher instead.</p>)}</li>)}</ul></Sheet>)}</>}</Load>
    </Page>
  );
}

export function ComplaintsPage() {
  const child = useChild();
  const query = useApi<Row[]>(`/family/${child.id}/complaints`);
  const [writing, setWriting] = useState(false);
  const send = useAction((v: Row) => api.post<Row>(`/family/${child.id}/complaints`, v), { done: (c) => `Sent. Your number is ${c.number}`, onDone: () => setWriting(false), quiet: true });
  return (
    <Page title="Complaints and concerns" actions={<Button look="primary" onClick={() => setWriting(true)}>Raise a concern</Button>}>
      <Sheet><Load query={query}>{(rows) => !rows.length ? <Empty title="Nothing raised yet">Tell the school about a problem and follow it until it is solved.</Empty> : <ul className="divide-y divide-rule">{rows.map((c) => <li key={c.id}><details><summary className="flex flex-wrap items-center gap-3 px-4 py-3.5 hover:bg-canvas"><span className="min-w-0 flex-1"><span className="block text-base font-medium">{c.subject}</span><span className="text-xs text-soft">{c.number}, {date(c.created_at)}</span></span><Status value={c.status} /></summary><div className="space-y-3 px-4 pb-4"><p className="max-w-[70ch] whitespace-pre-line">{c.body}</p>{c.owner && <p className="text-soft">{c.owner} is looking into it. You should hear by {date(c.due_on)}.</p>}{c.updates.map((u: Row) => <p key={u.id} className="rounded-md bg-panel px-3 py-2"><span className="block text-xs text-soft">{u.author_name}, {dateTime(u.created_at)}</span>{u.body}</p>)}{c.resolution && <Notice tone="good" title="How it was solved">{c.resolution}</Notice>}</div></details></li>)}</ul>}</Load></Sheet>
      <Drawer open={writing} onClose={() => setWriting(false)} title="Raise a concern"><Form fields={[{ name: "category", label: "About", kind: "choice", required: true, choices: [["academic", "Teaching and learning"], ["fees", "Fees"], ["transport", "Transport"], ["hostel", "Hostel"], ["safety", "Safety"], ["facilities", "Facilities"], ["staff", "A member of staff"], ["other", "Something else"]] }, { name: "subject", label: "In a few words", required: true, max_length: 160 }, { name: "body", label: "What happened?", kind: "long_text", required: true, max_length: 4000 }]} submit="Send" onCancel={() => setWriting(false)} onSubmit={(v) => send.mutateAsync(v)}><p className="text-soft">If a child is in danger, phone the school or 112 instead. Childline is 1098.</p></Form></Drawer>
    </Page>
  );
}

export function ConductPage() {
  const child = useChild();
  const query = useApi(`/family/${child.id}/conduct`);
  return <Page title="Conduct and care" intro={child.name}><Load query={query}>{(d) => <><Sheet title="Notes from the school">{d.incidents.length ? <ul className="divide-y divide-rule">{d.incidents.map((i: Row) => <li key={i.id} className="px-4 py-3"><p className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{i.category === "positive" ? "Good conduct" : words(i.category)}</span><span className="text-soft">{date(i.happened_on)}</span></p><p className="max-w-[70ch]">{i.description}</p>{i.actions.map((a: Row) => <p key={a.id ?? a.kind} className="text-soft">{words(a.kind)}{a.details && `: ${a.details}`}</p>)}</li>)}</ul> : <Empty title="Nothing recorded" />}</Sheet>{d.appointments.length > 0 && <Sheet title="Counsellor appointments"><ul className="divide-y divide-rule">{d.appointments.map((a: Row) => <li key={a.id ?? a.scheduled_at} className="flex justify-between gap-3 px-4 py-3"><span>{dateTime(a.scheduled_at)}</span><Status value={a.status} /></li>)}</ul></Sheet>}</>}</Load></Page>;
}

export function ProfilePage() {
  const child = useChild();
  const { portal } = useMe();
  const query = useApi(`/family/${child.id}/profile`);
  return (
    <Page title={portal === "student" ? "My record" : `${first(child.name)}'s record`} intro={portal === "parent" && <>Something wrong? <TextLink to="/family/privacy">Ask for a correction</TextLink>.</>}>
      <Load query={query} rows={7}>{({ student: s, guardians, achievements, certificates }) => <>
        <Sheet><div className="px-4 pt-4"><Person name={s.full_name} detail={`${s.section}, ${s.admission_no}`} fileId={s.photo_file_id} size={64} /></div><Facts columns={3} items={[["Date of birth", date(s.date_of_birth)], ["Admitted on", date(s.admitted_on)], ["Roll no.", s.roll_no], ["House", s.house], ["Blood group", s.blood_group], ["Mother tongue", s.mother_tongue], ["Address", [s.address, s.city, s.state, s.pincode].filter(Boolean).join(", ")], ["PEN", s.pen], ["Medical notes", s.medical_notes]]} /></Sheet>
        <Sheet title="Parents and guardians"><DataTable label="Guardians" rows={guardians} keyOf={(g) => g.phone + g.name} columns={[{ key: "name", label: "Name", render: (g) => <Person name={g.name} detail={words(g.relation)} /> }, { key: "phone", label: "Phone" }, { key: "can_pick_up", label: "May collect", render: (g) => (g.can_pick_up ? "Yes" : "No") }]} /></Sheet>
        {achievements.length > 0 && <Sheet title="Achievements"><ul className="divide-y divide-rule">{achievements.map((a: Row) => <li key={a.id} className="flex justify-between gap-3 px-4 py-2.5"><span><span className="font-medium">{a.title}</span><span className="block text-xs text-soft">{words(a.level)} level</span></span><span className="text-soft">{date(a.awarded_on)}</span></li>)}</ul></Sheet>}
        {certificates.length > 0 && <Sheet title="Certificates"><ul className="divide-y divide-rule">{certificates.map((c: Row) => <li key={c.id} className="flex items-center justify-between gap-3 px-4 py-2.5"><span>{c.title ?? words(c.kind)}<span className="block text-xs text-soft">{c.number}, {date(c.issued_on)}</span></span><Button small onClick={() => void openFile(`/family/${child.id}/certificates/${c.id}/pdf`)}>Open</Button></li>)}</ul></Sheet>}
      </>}</Load>
    </Page>
  );
}

const CONSENTS: [string, string, string][] = [["photographs", "Photographs and videos", "Use my child's picture on the school's own pages and printed material."], ["transport_tracking", "Bus tracking", "Use the bus's position to show me where my child's bus is."], ["apaar", "APAAR ID", "Create and store my child's APAAR ID. This is voluntary."], ["third_party_messages", "SMS and WhatsApp", "Send me messages through SMS and WhatsApp providers."]];

export function PrivacyPage() {
  const child = useChild();
  const query = useApi(`/family/${child.id}/privacy`);
  const [asking, setAsking] = useState(false);
  const consent = useAction((v: Row) => api.post(`/family/${child.id}/privacy/consent`, v), { done: "Your choice is saved" });
  const ask = useAction((v: Row) => api.post(`/family/${child.id}/privacy/requests`, v), { done: "Request sent to the school", onDone: () => setAsking(false), quiet: true });
  return (
    <Page title="Privacy and consent" intro={`What the school may do with ${first(child.name)}'s information. You can change these at any time.`} actions={<Button look="primary" onClick={() => setAsking(true)}>Make a request</Button>}>
      <Load query={query}>{(d) => <>
        <Sheet title="Your choices" className="max-w-3xl"><ul className="divide-y divide-rule px-4 pb-2">{CONSENTS.map(([purpose, label, help]) => { const now = d.consents.find((c: Row) => c.purpose === purpose); return <li key={purpose} className="py-2.5"><Tick label={<span className="font-medium">{label}</span>} help={`${help}${now ? ` ${now.given ? "Agreed" : "Refused"} on ${date(now.recorded_on)}.` : " Not decided yet."}`} checked={Boolean(now?.given)} onChange={(event) => consent.mutate({ purpose, given: event.target.checked })} /></li>; })}</ul></Sheet>
        <Sheet title="Your requests" className="max-w-3xl"><DataTable label="Requests" rows={d.requests} columns={[{ key: "kind", label: "Request", render: (r) => <span>{words(r.kind)}<span className="block text-xs text-soft">{r.details}</span></span> }, { key: "due_on", label: "Answer by", render: (r) => date(r.due_on) }, { key: "status", label: "Status", render: (r) => <Status value={r.status} /> }, { key: "response", label: "Answer", minor: true }]} empty={<Empty title="No requests yet" />} /></Sheet>
      </>}</Load>
      <Drawer open={asking} onClose={() => setAsking(false)} title="Make a request"><Form fields={[{ name: "kind", label: "I want to", kind: "choice", required: true, choices: [["access", "See what the school holds"], ["correction", "Correct something"], ["erasure", "Have something erased"], ["withdraw_consent", "Withdraw a consent"]] }, { name: "details", label: "Details", kind: "long_text", required: true, max_length: 2000 }]} submit="Send request" onCancel={() => setAsking(false)} onSubmit={(v) => ask.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

