import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, dayMonth, percent, plural, time } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Figures, Load, Notice, Person, Status, Tag, cx } from "../ui/basic";
import { Bars } from "../ui/charts";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { type FieldSpec, Form, Select } from "../ui/form";
import { DownloadSimple, Plus } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { SheetProgress } from "./home";
import { ClassSelect, SectionSelect, useSection, useStructure } from "./pickers";

const KINDS: [string, string][] = [["unit_test", "Unit test"], ["periodic", "Periodic test"], ["term", "Term examination"], ["pre_board", "Pre-board"], ["annual", "Annual examination"]];
const EXAM: FieldSpec[] = [
  { name: "name", label: "Name", required: true, max_length: 120, placeholder: "Half-yearly examination" }, { name: "kind", label: "Type", kind: "choice", required: true, choices: KINDS, default: "term" },
  { name: "weight", label: "Weight in the year, %", kind: "decimal", min: 0, max: 100, default: 100, required: true, help: "How much it counts towards the annual report card." },
  { name: "instructions", label: "Instructions for students", kind: "long_text" },
];
/** Each stage, what it is called, and the button that leads to it. */
const STAGES: Record<string, { label: string; action: string; ask: string }> = {
  draft: { label: "Draft", action: "Back to draft", ask: "Students and parents will no longer see the schedule." },
  scheduled: { label: "Scheduled", action: "Announce the schedule", ask: "Students and parents will see the date sheet." },
  marks_entry: { label: "Marks entry", action: "Open marks entry", ask: "Teachers can enter marks for their own sections." },
  review: { label: "In review", action: "Close marks entry", ask: "Teachers can no longer change marks. Results are calculated for checking." },
  approved: { label: "Approved", action: "Approve results", ask: "Results are locked and ready to publish." },
  published: { label: "Published", action: "Publish results", ask: "Students and parents will be told, and can see their results straight away." },
};
const FLOW = Object.keys(STAGES);

export default function Exams() {
  const { can } = useSession();
  const navigate = useNavigate();
  const [search, setSearch] = useSearchParams();
  const query = useApi<Row[]>("/exams");
  const open = search.get("new") === "1";
  const add = useAction((v: Row) => api.post<Row>("/exams", v), { done: "Examination created", onDone: (e) => navigate(`/app/exams/${e.id}`), quiet: true });
  return (
    <Page title="Examinations" actions={can("exams.manage") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setSearch({ new: "1" })}>New examination</Button>}>
      <Sheet>
        <DataTable label="Examinations" rows={query.data && [...query.data].sort((a, b) => (b.starts_on ?? "9999").localeCompare(a.starts_on ?? "9999"))} error={query.error} to={(e) => `/app/exams/${e.id}`} columns={[
          { key: "name", label: "Examination", render: (e) => <span className="font-medium">{e.name}<span className="block text-xs font-normal text-soft">{KINDS.find(([k]) => k === e.kind)?.[1]}</span></span> },
          { key: "starts_on", label: "Dates", render: (e) => (e.starts_on ? `${dayMonth(e.starts_on)} to ${date(e.ends_on)}` : <span className="text-soft">Not scheduled</span>) },
          { key: "classes", label: "Classes", render: (e) => (e.classes.length > 3 ? `${e.classes[0]} to ${e.classes.at(-1)}` : e.classes.join(", ") || "–") }, { key: "weight", label: "Weight", num: true, minor: true, render: (e) => percent(e.weight) },
          { key: "status", label: "Stage", render: (e) => <Status value={e.status} label={STAGES[e.status].label} /> },
        ]} empty={<Empty title="No examinations this year" action={can("exams.manage") && <Button look="primary" onClick={() => setSearch({ new: "1" })}>Create the first one</Button>}>Papers and mark sheets are created for you from each class's subjects and your board's rules.</Empty>} />
      </Sheet>
      <Drawer open={open} onClose={() => setSearch({})} title="New examination"><Form fields={EXAM} submit="Create examination" onCancel={() => setSearch({})} onSubmit={(v) => add.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

export function ExamPage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const navigate = useNavigate();
  const query = useApi(`/exams/${id}`);
  const [open, setOpen] = useState<"edit" | "class" | null>(null);
  const [paper, setPaper] = useState<Row | null>(null);
  const confirm = useConfirm();
  const close = () => { setOpen(null); setPaper(null); };
  const save = useAction((v: Row) => api.put(`/exams/${id}`, v), { done: "Changes saved", onDone: close, quiet: true });
  const classes = useAction((v: Row) => api.post(`/exams/${id}/classes`, v), { done: "Papers added", onDone: close, quiet: true });
  const schedule = useAction((v: Row) => api.patch(`/exam-papers/${paper?.id}`, v), { done: "Paper scheduled", onDone: close, quiet: true });
  const removePaper = useAction((paperId: string) => api.delete(`/exam-papers/${paperId}`), { done: "Paper removed" });
  const move = useAction((status: string) => api.post(`/exams/${id}/status`, { status }), { done: (_, status) => `${STAGES[status].label}` });
  const remove = useAction(() => api.delete(`/exams/${id}`), { done: "Examination deleted", onDone: () => navigate("/app/exams") });
  return (
    <Load query={query} rows={8}>
      {(e) => {
        const at = FLOW.indexOf(e.status);
        const next = FLOW[at + 1];
        const manage = can("exams.manage");
        const allowed = next && (["approved", "published"].includes(next) ? can("exams.publish") : manage);
        const counts = e.sheets.reduce((all: Record<string, number>, s: Row) => ({ ...all, [s.status]: (all[s.status] ?? 0) + 1 }), {});
        const editable = manage && at < 2;
        const go = async (status: string) => (await confirm({ title: `${STAGES[status].action}?`, body: STAGES[status].ask, action: STAGES[status].action })) && move.mutate(status);
        return (
          <Page
            title={e.name} back={{ to: "/app/exams", label: "Examinations" }} intro={<span className="flex flex-wrap items-center gap-3"><Status value={e.status} label={STAGES[e.status].label} />{e.starts_on && <span>{dayMonth(e.starts_on)} to {date(e.ends_on)}</span>}<span>Counts for {percent(e.weight)} of the year</span></span>}
            actions={<>
              {allowed && e.papers.length > 0 && <Button look="primary" busy={move.isPending} onClick={() => void go(next)}>{STAGES[next].action}</Button>}
              {manage && <Menu trigger={(show) => <Button onClick={show}>More</Button>} items={[{ label: "Edit details", onSelect: () => setOpen("edit") }, at === 3 && { label: "Reopen marks entry", onSelect: () => void go("marks_entry") }, at === 1 && { label: "Back to draft", onSelect: () => void go("draft") }, at === 0 && { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${e.name}?`, body: "Its papers are deleted too.", action: "Delete", danger: true })) && remove.mutate() }]} />}
            </>}
          >
            {e.sheets.length > 0 && at >= 2 && at < 5 && <Sheet title="Marks entry"><SheetProgress counts={counts} /></Sheet>}
            <Tabbed
              tabs={[
                { key: "papers", label: "Date sheet", content: () => <Papers rows={e.papers} editable={editable} onEdit={setPaper} onRemove={async (p) => { if (await confirm({ title: `Remove ${p.subject} for ${p.class}?`, action: "Remove", danger: true })) removePaper.mutate(p.id); }} onAdd={() => setOpen("class")} /> },
                { key: "sheets", label: "Mark sheets", hidden: !e.sheets.length, content: () => <SheetList rows={e.sheets} /> },
                { key: "results", label: "Results", hidden: at < 3, content: () => <ExamResults exam={e} /> },
              ]}
              actions={editable && <Button small icon={<Plus size={14} weight="bold" />} onClick={() => setOpen("class")}>Add classes</Button>}
            />
            <Drawer open={open === "edit"} onClose={close} title="Edit examination"><Form fields={EXAM} values={e} submit="Save changes" onCancel={close} onSubmit={(v) => save.mutateAsync(v)} /></Drawer>
            <Drawer open={open === "class"} onClose={close} title="Add classes"><AddClasses taken={new Set(e.papers.map((p: Row) => p.class_id))} onSubmit={(v) => classes.mutateAsync(v)} onCancel={close} /></Drawer>
            <Modal open={paper !== null} onClose={close} title={`${paper?.subject}, ${paper?.class}`}>{paper && <Form values={paper} fields={[{ name: "date", label: "Date", kind: "date", required: true }, { name: "starts_at", label: "Starts at", kind: "time", required: true }, { name: "minutes", label: "Minutes", kind: "integer", min: 5, max: 600, required: true }, { name: "room_id", label: "Room", kind: "reference", reference: "rooms" }]} submit="Save paper" onCancel={close} onSubmit={(v) => schedule.mutateAsync(v)} />}</Modal>
          </Page>
        );
      }}
    </Load>
  );
}

function AddClasses({ taken, onSubmit, onCancel }: { taken: Set<string>; onSubmit: (v: Row) => Promise<unknown>; onCancel: () => void }) {
  const classes = useStructure().filter((c) => !taken.has(c.id));
  if (!classes.length) return <Empty title="Every class is already included" />;
  return <Form fields={[{ name: "class_ids", label: "Classes", kind: "checks", required: true, choices: classes.map((c) => [c.id, c.name]) }, { name: "single_max", label: "One written test out of", kind: "decimal", min: 1, max: 1000, help: "Leave empty to divide marks the way your board's rules say." }]} submit="Add papers" onCancel={onCancel} onSubmit={(v) => onSubmit({ single_max: null, ...v })}><p className="text-soft">One paper is added for every subject of each class.</p></Form>;
}

function Papers({ rows, editable, onEdit, onRemove, onAdd }: { rows: Row[]; editable: boolean; onEdit: (p: Row) => void; onRemove: (p: Row) => void; onAdd: () => void }) {
  const [klass, setKlass] = useState("");
  const shown = rows.filter((p) => !klass || p.class_id === klass);
  return (
    <>
      <Toolbar><ClassSelect value={klass} onChange={setKlass} /></Toolbar>
      <DataTable label="Date sheet" rows={shown} onRow={editable ? onEdit : undefined} columns={[
        { key: "subject", label: "Paper", render: (p) => <span className="font-medium">{p.subject}<span className="block text-xs font-normal text-soft">{p.class}</span></span> }, { key: "date", label: "Date", render: (p) => (p.date ? date(p.date) : <Tag tone="warn">Not set</Tag>) },
        { key: "starts_at", label: "Time", render: (p) => (p.starts_at ? `${time(p.starts_at)}, ${p.minutes} min` : "–") }, { key: "max_marks", label: "Marks", num: true, render: (p) => count(p.max_marks) }, { key: "parts", label: "Divided into", minor: true, render: (p) => <span className="text-soft">{p.components.map((c: Row) => `${c.name} ${count(Number(c.max))}`).join(", ")}</span> },
      ]} actions={editable ? (p) => <Menu label={`Actions for ${p.subject}, ${p.class}`} items={[{ label: "Set date and room", onSelect: () => onEdit(p) }, { label: "Remove", danger: true, onSelect: () => onRemove(p) }]} /> : undefined} empty={<Empty title="No papers yet" action={editable && <Button look="primary" onClick={onAdd}>Add classes</Button>}>Choose the classes that take this examination.</Empty>} />
    </>
  );
}

function SheetList({ rows }: { rows: Row[] }) {
  const { portal } = useMe();
  const [{ state }, set] = useFilters({ state: "" });
  const shown = rows.filter((s) => !state || s.status === state);
  return (
    <>
      <Toolbar><Select aria-label="Status" className="!w-auto" empty="Every status" choices={[["pending", "Not started"], ["in_progress", "Being entered"], ["submitted", "To verify"], ["returned", "Returned"], ["verified", "Verified"]]} value={state} onChange={(event) => set({ state: event.target.value })} /></Toolbar>
      <DataTable label="Mark sheets" rows={shown} to={(s) => `/app/exams/marks/${s.id}`} columns={[
        { key: "subject", label: "Mark sheet", render: (s) => <span className="font-medium">{s.section}, {s.subject}<span className="block text-xs font-normal text-soft">{s.exam}</span></span> }, ...(portal === "teacher" ? [] : [{ key: "evaluator", label: "Teacher", render: (s: Row) => s.evaluator ?? <span className="text-bad">Nobody assigned</span> }]),
        { key: "entered", label: "Entered", num: true, minor: true }, { key: "date", label: "Paper on", minor: true, render: (s) => date(s.date) }, { key: "status", label: "Status", render: (s) => <Status value={s.status} label={{ pending: "Not started", in_progress: "Being entered", submitted: "To verify" }[s.status as string]} /> },
      ]} empty={<Empty title="No mark sheets here" />} />
    </>
  );
}

/** A teacher's own sheets, or everyone's for the examination desk. */
export function Marks() {
  const { portal } = useMe();
  const query = useApi<Row[]>("/mark-sheets");
  return <Page title={portal === "teacher" ? "Your mark sheets" : "Marks"}><Sheet><Load query={query}>{(rows) => (rows.length ? <SheetList rows={rows} /> : <Empty title="No marks to enter right now">Sheets appear here when an examination opens for marks.</Empty>)}</Load></Sheet></Page>;
}

const STATES: [string, string][] = [["scored", "Marked"], ["absent", "Absent"], ["medical", "Medical leave"], ["exempt", "Exempt"]];

/** A keyboard-first grid: Enter and the arrow keys move between students, and work is saved as you go. */
export function MarkSheet() {
  const { id = "" } = useParams();
  const query = useApi(`/mark-sheets/${id}`);
  const [edits, setEdits] = useState<Record<string, { marks: Record<string, string>; state: string }>>({});
  const [returning, setReturning] = useState(false);
  const grid = useRef<HTMLTableElement>(null);
  const confirm = useConfirm();
  const navigate = useNavigate();
  const sheet = query.data;
  const parts: Row[] = sheet?.components ?? [];
  const of = (s: Row) => edits[s.id] ?? { marks: Object.fromEntries(parts.map((c) => [c.code, s.marks[c.code] ?? ""])), state: s.state ?? "scored" };
  const over = (value: string, max: string) => value !== "" && (Number.isNaN(Number(value)) || Number(value) < 0 || Number(value) > Number(max));
  const rows = () => Object.entries(edits).map(([student_id, e]) => ({ student_id, state: e.state, marks: e.state === "scored" ? Object.fromEntries(Object.entries(e.marks).filter(([, v]) => v !== "")) : {} }));
  const save = useAction((submit: boolean) => api.put(`/mark-sheets/${id}`, { rows: submit ? (sheet?.students ?? []).map((s: Row) => ({ student_id: s.id, state: of(s).state, marks: of(s).state === "scored" ? Object.fromEntries(Object.entries(of(s).marks).filter(([, v]) => v !== "")) : {} })) : rows(), submit }), {
    done: (_, submit) => (submit ? "Marks submitted for verification" : "Marks saved"), onDone: (_, submit) => { setEdits({}); if (submit) navigate("/app/exams/marks"); },
  });
  const review = useAction((v: Row) => api.post(`/mark-sheets/${id}/review`, v), { done: (_, v) => (v.approve ? "Marks verified" : "Sheet returned to the teacher"), onDone: () => setReturning(false), quiet: true });
  const dirty = Object.keys(edits).length;
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const move = (event: React.KeyboardEvent<HTMLInputElement>, row: number, column: number) => {
    const step = { ArrowDown: [1, 0], Enter: [1, 0], ArrowUp: [-1, 0] }[event.key];
    if (!step) return;
    event.preventDefault();
    grid.current?.querySelector<HTMLInputElement>(`[data-cell="${row + step[0]}-${column}"]`)?.select();
  };
  return (
    <Load query={query} rows={10}>
      {(d) => {
        const invalid = d.students.some((s: Row) => of(s).state === "scored" && parts.some((c) => over(of(s).marks[c.code], c.max)));
        const missing = d.students.filter((s: Row) => of(s).state === "scored" && parts.some((c) => of(s).marks[c.code] === "")).length;
        return (
          <Page title={`${d.section}, ${d.subject}`} back={{ to: "/app/exams/marks", label: "Marks" }} intro={<span className="flex flex-wrap items-center gap-3">{d.exam}<Status value={d.status} label={{ pending: "Not started", in_progress: "Being entered", submitted: "To verify" }[d.status as string]} />{missing > 0 ? <span>{plural(missing, "student")} left</span> : <span>All entered</span>}</span>}
            actions={d.can_verify && <><Button onClick={() => setReturning(true)}>Return to teacher</Button><Button look="primary" onClick={() => review.mutate({ approve: true, remarks: "" })}>Verify marks</Button></>}>
            {d.remarks && <Notice tone="warn" title="Returned with a note">{d.remarks}</Notice>}
            {!d.editable && !d.can_verify && <Notice title="These marks are locked">Ask the examination desk if something needs to change.</Notice>}
            <section className="hang bg-paper">
              <div className="overflow-x-auto">
                <table ref={grid} className="grid-table" aria-label="Marks">
                  <thead><tr><th>Student</th>{parts.map((c) => <th key={c.code} className="num">{c.name}<span className="block font-normal">out of {count(Number(c.max))}</span></th>)}<th className="num">Total</th><th>Status</th></tr></thead>
                  <tbody>
                    {d.students.map((s: Row, r: number) => {
                      const e = of(s);
                      const change = (next: Partial<typeof e>) => setEdits({ ...edits, [s.id]: { ...e, ...next } });
                      const total = parts.reduce((sum, c) => sum + (Number(e.marks[c.code]) || 0), 0);
                      return (
                        <tr key={s.id} className={cx(edits[s.id] && "bg-brand-wash")}>
                          <td><span className="font-medium">{s.full_name}</span><span className="block text-xs text-soft">Roll no. {s.roll_no ?? "–"}</span></td>
                          {parts.map((c, k) => { const bad = e.state === "scored" && over(e.marks[c.code], c.max); return <td key={c.code} className="num !px-1.5"><input data-cell={`${r}-${k}`} inputMode="decimal" aria-label={`${c.name} for ${s.full_name}`} aria-invalid={bad || undefined} title={bad ? `Enter 0 to ${count(Number(c.max))}` : undefined} disabled={!d.editable || e.state !== "scored"} className="control !w-20 text-right tabular-nums" value={e.state === "scored" ? e.marks[c.code] : ""} onFocus={(event) => event.target.select()} onKeyDown={(event) => move(event, r, k)} onChange={(event) => change({ marks: { ...e.marks, [c.code]: event.target.value.trim() } })} /></td>; })}
                          <td className="num font-semibold">{e.state === "scored" ? count(total) : "–"}</td>
                          <td><Select aria-label={`Status of ${s.full_name}`} className="!w-36" choices={STATES} disabled={!d.editable} value={e.state} onChange={(event) => change({ state: event.target.value })} /></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {d.editable && (
                <div className="sticky bottom-[3.6rem] flex flex-wrap items-center justify-end gap-2 border-t border-line bg-paper px-4 py-3 lg:bottom-0">
                  <p className="mr-auto text-soft">{invalid ? <span className="font-medium text-bad">Some marks are above the maximum</span> : dirty ? `${plural(dirty, "row")} not saved yet` : "Press Enter to move down"}</p>
                  <Button disabled={!dirty || invalid} busy={save.isPending} onClick={() => save.mutate(false)}>Save</Button>
                  <Button look="primary" disabled={invalid || missing > 0} busy={save.isPending} onClick={async () => (await confirm({ title: "Submit these marks?", body: "You won't be able to change them unless the examination desk returns the sheet.", action: "Submit" })) && save.mutate(true)}>Submit for verification</Button>
                </div>
              )}
            </section>
            <Modal open={returning} onClose={() => setReturning(false)} title="Return to the teacher"><Form fields={[{ name: "remarks", label: "What needs to change?", kind: "long_text", required: true }]} submit="Return sheet" onCancel={() => setReturning(false)} onSubmit={(v) => review.mutateAsync({ approve: false, ...v })} /></Modal>
          </Page>
        );
      }}
    </Load>
  );
}

function ExamResults({ exam }: { exam: Row }) {
  const [{ class_id }, set] = useFilters({ class_id: "" });
  const results = useApi<Row[]>(`/exams/${exam.id}/results`, { class_id });
  const analytics = useApi(`/exams/${exam.id}/analytics`, { class_id });
  return (
    <>
      <Toolbar><ClassSelect value={class_id} onChange={(value) => set({ class_id: value })} /><span className="ml-auto"><Button icon={<DownloadSimple size={17} />} onClick={() => void openFile(`/exams/${exam.id}/results/export`, { class_id })}>Excel</Button></span></Toolbar>
      {analytics.data && analytics.data.students > 0 && (
        <>
          <Figures items={[{ label: "Students", value: count(analytics.data.students) }, { label: "Average", value: percent(analytics.data.average) }, { label: "Passed", value: percent(analytics.data.pass_percent) }, ...(analytics.data.incomplete ? [{ label: "Incomplete", value: count(analytics.data.incomplete) }] : [])]} />
          <div className="grid gap-x-8 pb-2 md:grid-cols-3">
            <div><h3 className="px-4 pb-2">Average by subject</h3><Bars label="Average by subject" max={100} format={percent} rows={analytics.data.subjects.map((s: Row) => ({ label: s.subject, value: s.average, note: `${percent(s.pass_percent)} passed` }))} /></div>
            <div><h3 className="px-4 pb-2">Average by section</h3><Bars label="Average by section" max={100} format={percent} rows={analytics.data.sections.map((s: Row) => ({ label: s.section, value: s.average, note: `${percent(s.pass_percent)} passed` }))} /></div>
            <div><h3 className="px-4 pb-2">Students at each grade</h3><Bars label="Students at each grade" format={count} rows={analytics.data.grades.map((g: Row) => ({ label: g.grade, value: g.students }))} /></div>
          </div>
        </>
      )}
      <DataTable label="Results" rows={results.data} error={results.error} to={(r) => `/app/students/${r.student_id}?tab=results`} columns={[
        { key: "student", label: "Student", render: (r) => <Person name={r.student} detail={`${r.section}, ${r.admission_no}`} /> }, { key: "total", label: "Marks", num: true, render: (r) => `${count(r.total)} / ${count(r.max_marks)}` }, { key: "percent", label: "Percent", num: true, render: (r) => percent(r.percent) },
        { key: "grade", label: "Grade" }, ...(results.data?.some((r) => r.section_rank) ? [{ key: "section_rank", label: "Rank", num: true }] : []), { key: "outcome", label: "Result", render: (r) => <Status value={r.outcome} /> },
      ]} empty={<Empty title="Results haven't been calculated yet" />} />
    </>
  );
}

export function Rechecks() {
  const query = useApi<Row[]>("/exam-rechecks");
  const [open, setOpen] = useState<Row | null>(null);
  const finish = useAction((v: Row) => api.post(`/exam-rechecks/${open?.id}/finish`, v), { done: "The family has been told", onDone: () => setOpen(null), quiet: true });
  const parts: Row[] = open?.components ?? [];
  return (
    <Page title="Recheck requests" back={{ to: "/app/exams", label: "Examinations" }}>
      <Sheet><DataTable label="Recheck requests" rows={query.data} error={query.error} columns={[{ key: "student", label: "Student", render: (r) => <Person name={r.student} detail={`${r.subject}, ${r.exam}`} /> }, { key: "reason", label: "Reason" }, { key: "status", label: "Status", render: (r) => <Status value={r.status} /> }, { key: "response", label: "Reply", minor: true }]} actions={(r) => (r.status === "requested" || r.status === "open" || r.status === "pending" ? <Button small look="primary" onClick={() => setOpen(r)}>Decide</Button> : null)} empty={<Empty title="No recheck requests">Families can ask for a recheck for a limited time after results are published.</Empty>} /></Sheet>
      <Drawer open={open !== null} onClose={() => setOpen(null)} title={open ? `${open.student}, ${open.subject}` : ""}>
        {open && <Form fields={[{ name: "accept", label: "The marks change", kind: "boolean", help: "Enter the corrected marks below." }, ...parts.map((c): FieldSpec => ({ name: `m_${c.code}`, label: `${c.name}, out of ${count(Number(c.max))}`, kind: "decimal", min: 0, max: Number(c.max), required: true, when: (v) => Boolean(v.accept) })), { name: "response", label: "Reply to the family", kind: "long_text", required: true, max_length: 500 }]} submit="Finish recheck" onCancel={() => setOpen(null)} onSubmit={(v) => finish.mutateAsync({ accept: Boolean(v.accept), response: v.response, marks: Object.fromEntries(parts.filter((c) => v[`m_${c.code}`] !== undefined).map((c) => [c.code, v[`m_${c.code}`]])) })} />}
      </Drawer>
    </Page>
  );
}

// Report cards ----------------------------------------------------------------------------------------------------

export function ReportCards() {
  const [{ section: picked }, set] = useFilters({ section: "" });
  const section = useSection(picked);
  const { can } = useSession();
  return (
    <Page title="Report cards" intro="Built from published examinations, attendance and the grades your class teachers give.">
      <Tabbed tabs={[
        { key: "cards", label: "Report cards", content: () => <Cards section={section} onSection={(value) => set({ section: value })} /> },
        { key: "grades", label: "Other grades", hidden: !can("exams.marks", "exams.manage"), content: () => <CoScholastic section={section} onSection={(value) => set({ section: value })} /> },
      ]} />
    </Page>
  );
}

type SectionProps = { section: string; onSection: (id: string) => void };

function Cards({ section, onSection }: SectionProps) {
  const { can } = useSession();
  const query = useApi<Row[]>(section ? "/report-cards" : null, { section_id: section });
  const [remark, setRemark] = useState<Row | null>(null);
  const [job, setJob] = useState<string | null>(null);
  const confirm = useConfirm();
  const prepare = useAction(() => api.post<Row>(`/report-cards/${section}/prepare`), { done: (r) => `${plural(r.prepared, "report card")} prepared` });
  const publish = useAction(() => api.post<Row>(`/report-cards/${section}/publish`), { done: (r) => `${plural(r.published, "report card")} published` });
  const write = useAction((v: Row) => api.patch(`/report-cards/${remark?.id}/remark`, v), { done: "Remark saved", onDone: () => setRemark(null), quiet: true });
  const all = useAction(() => api.post<Row>("/document-jobs", { kind: "report_cards", section_id: section }), { onDone: (j) => setJob(j.id) });
  const waiting = query.data?.some((c) => !c.is_published);
  return (
    <>
      <Toolbar>
        <SectionSelect value={section} onChange={onSection} />
        {section && <span className="ml-auto flex flex-wrap gap-2">
          {query.data && query.data.length > 0 && can("documents.issue") && <Button busy={all.isPending} onClick={() => all.mutate()}>All in one PDF</Button>}
          {can("exams.manage") && <Button busy={prepare.isPending} onClick={() => prepare.mutate()}>{query.data?.length ? "Prepare again" : "Prepare"}</Button>}
          {can("exams.publish") && waiting && <Button look="primary" busy={publish.isPending} onClick={async () => (await confirm({ title: "Publish these report cards?", body: "Parents and students can open them straight away. They can't be changed afterwards.", action: "Publish" })) && publish.mutate()}>Publish</Button>}
        </span>}
      </Toolbar>
      {job && <JobNotice id={job} onClose={() => setJob(null)} />}
      {!section ? <Empty title="Choose a section" /> : (
        <DataTable label="Report cards" rows={query.data} error={query.error} columns={[
          { key: "student", label: "Student", render: (c) => <span className="font-medium">{c.student}</span> }, { key: "percent", label: "Year so far", num: true, render: (c) => percent(c.percent) }, { key: "grade", label: "Grade" }, { key: "outcome", label: "Result", render: (c) => <Status value={c.outcome} /> },
          { key: "attendance", label: "Attendance", num: true, minor: true, render: (c) => percent(c.attendance) }, { key: "teacher_remark", label: "Remark", minor: true, render: (c) => c.teacher_remark || <span className="text-faint">None</span> }, { key: "is_published", label: "Published", render: (c) => (c.is_published ? "Yes" : "No") },
        ]} actions={(c) => <Menu label={`Actions for ${c.student}`} items={[{ label: "Open PDF", onSelect: () => void openFile(`/report-cards/${c.id}/pdf`) }, !c.is_published && can("exams.marks", "exams.manage") && { label: "Write a remark", onSelect: () => setRemark(c) }]} />} empty={<Empty title="Not prepared yet">Prepare them once at least one examination has been published for this class.</Empty>} />
      )}
      <Modal open={remark !== null} onClose={() => setRemark(null)} title={`Remark for ${remark?.student}`}>{remark && <Form fields={[{ name: "remark", label: "Class teacher's remark", kind: "long_text", required: true, max_length: 500, default: remark.teacher_remark }]} submit="Save remark" onCancel={() => setRemark(null)} onSubmit={(v) => write.mutateAsync(v)} />}</Modal>
    </>
  );
}

/** Follows a document being made in the background and offers it when ready. */
export function JobNotice({ id, onClose }: { id: string; onClose: () => void }) {
  const [every, setEvery] = useState<number | undefined>(1500);
  const { data } = useApi(`/jobs/${id}`, undefined, { every });
  const finished = data?.status === "done";
  const failed = data?.status === "failed";
  useEffect(() => { if (finished || failed) setEvery(undefined); }, [finished, failed]);
  return (
    <div className="p-4">
      <Notice tone={failed ? "bad" : finished ? "good" : "note"} title={failed ? "The document could not be made" : finished ? "Your document is ready" : "Making your document…"} action={<span className="flex gap-2">{finished && data.file_id && <OpenFile id={data.file_id} />}<Button small look="quiet" onClick={onClose}>Dismiss</Button></span>}>{failed ? data?.message : !finished && "You can carry on working. This usually takes under a minute."}</Notice>
    </div>
  );
}

function OpenFile({ id }: { id: string }) {
  return <Button small look="primary" onClick={async () => { const { url } = await api.get(`/files/${id}/link`); window.open(url, "_blank", "noopener"); }}>Open</Button>;
}

function CoScholastic({ section, onSection }: SectionProps) {
  const query = useApi(section ? `/co-scholastic/${section}` : null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const save = useAction(() => api.put("/co-scholastic", { section_id: section, rows: Object.entries(edits).filter(([, grade]) => grade).map(([key, grade]) => { const [student_id, area] = key.split("|"); return { student_id, area, grade }; }) }), { done: "Grades saved", onDone: () => setEdits({}) });
  return (
    <>
      <Toolbar><SectionSelect value={section} onChange={(value) => { onSection(value); setEdits({}); }} />{section && <Button look="primary" className="ml-auto" disabled={!Object.keys(edits).length} busy={save.isPending} onClick={() => save.mutate()}>Save grades</Button>}</Toolbar>
      {!section ? <Empty title="Choose a section">Grade art, sport, discipline and the other areas your board asks for.</Empty> : (
        <Load query={query}>
          {(d) => !d.areas.length ? <Empty title="This class has no areas to grade" /> : (
            <div className="overflow-x-auto"><table className="grid-table" aria-label="Other grades"><thead><tr><th>Student</th>{d.areas.map((a: string) => <th key={a} className="whitespace-normal">{a}</th>)}</tr></thead>
              <tbody>{d.students.map((s: Row) => <tr key={s.id}><td className="font-medium whitespace-nowrap">{s.full_name}</td>{d.areas.map((a: string) => <td key={a}><Select aria-label={`${a} for ${s.full_name}`} className="!w-24" empty="–" choices={d.grades.map((g: string) => [g, g])} value={edits[`${s.id}|${a}`] ?? s.values[a] ?? ""} onChange={(event) => setEdits({ ...edits, [`${s.id}|${a}`]: event.target.value })} /></td>)}</tr>)}</tbody></table></div>
          )}
        </Load>
      )}
    </>
  );
}

