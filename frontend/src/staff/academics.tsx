import { useState } from "react";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, dayMonth, longDate, monthYear, plural, today, words } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Load, Meter, Notice, Status, Tag, cx } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Form, Input, Select, Tick } from "../ui/form";
import { Plus, X } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { ClassSelect, SectionSelect, useClassOf, useClassSubjects, useSection } from "./pickers";
import { Register } from "./register";

export default function Academics() {
  return (
    <Page title="Classes and subjects">
      <Tabbed tabs={[
        { key: "classes", label: "Classes", content: () => <Classes /> },
        { key: "teaching", label: "Who teaches what", content: () => <Teaching /> },
        { key: "subjects", label: "Subjects", content: () => <Register resource="subjects" /> },
        { key: "class-subjects", label: "Subjects by class", content: () => <ClassSubjects /> },
        { key: "optional", label: "Optional subjects", content: () => <OptionalSubjects /> },
        { key: "rules", label: "Marks and pass rules", content: () => <Policies /> },
        { key: "years", label: "Academic years", content: () => <Years /> },
      ]} />
    </Page>
  );
}

function Classes() {
  const structure = useApi<Row[]>("/academics/structure");
  const [adding, setAdding] = useState<{ klass?: Row; section?: Row } | null>(null);
  const [klass, setKlass] = useState(false);
  const confirm = useConfirm();
  const save = useAction((values: Row) => (adding?.section ? api.patch(`/academics/sections/${adding.section.id}`, values) : api.post("/academics/sections", { ...values, class_id: adding?.klass?.id })), { done: "Section saved", onDone: () => setAdding(null), quiet: true });
  const addClass = useAction((values: Row) => api.post("/academics/classes", values), { done: "Class added", onDone: () => setKlass(false), quiet: true });
  const remove = useAction((id: string) => api.delete(`/academics/sections/${id}`), { done: "Section deleted" });
  return (
    <>
      <Toolbar><span className="ml-auto"><Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setKlass(true)}>Add a class</Button></span></Toolbar>
      <Load query={structure} rows={8}>
        {(rows) => !rows.length ? <Empty title="No classes yet">Add classes one at a time, or let the setup guide create them all at once.</Empty> : (
          <table className="grid-table" aria-label="Classes and sections">
            <thead><tr><th>Class</th><th>Sections</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  <td className="w-40 align-top !pt-4 font-medium">{c.name}</td>
                  <td>
                    <ul className="divide-y divide-rule">
                      {c.sections.map((s: Row) => (
                        <li key={s.id} className="flex flex-wrap items-center gap-x-5 gap-y-1 py-1.5">
                          <span className="w-8 font-semibold">{s.name}</span>
                          <span className="w-44 min-w-0 truncate text-soft">{s.class_teacher ?? "No class teacher"}</span>
                          <span className="flex min-w-32 flex-1 items-center gap-2.5"><span className="w-28 max-sm:hidden"><Meter label={`Seats filled in ${c.name} ${s.name}`} value={(s.students / s.capacity) * 100} tone={s.students >= s.capacity ? "bad" : "good"} /></span><span className="tabular-nums text-soft">{s.students} of {s.capacity}</span></span>
                          <Menu label={`Actions for ${c.name} ${s.name}`} items={[{ label: "Edit", onSelect: () => setAdding({ klass: c, section: s }) }, { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${c.name} ${s.name}?`, body: "Only an empty section can be deleted.", action: "Delete", danger: true })) && remove.mutate(s.id) }]} />
                        </li>
                      ))}
                      <li className="py-1"><Button small look="quiet" icon={<Plus size={13} weight="bold" />} onClick={() => setAdding({ klass: c })}>Add a section</Button></li>
                    </ul>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Load>
      <Modal open={adding !== null} onClose={() => setAdding(null)} title={adding?.section ? `${adding.klass?.name} ${adding.section.name}` : `New section in ${adding?.klass?.name}`}>
        {adding && <Form values={adding.section} changesOnly={Boolean(adding.section)} fields={[{ name: "name", label: "Section", required: true, half: true, max_length: 20 }, { name: "capacity", label: "Seats", kind: "integer", required: true, min: 1, default: 40 }, { name: "class_teacher_id", label: "Class teacher", kind: "reference", reference: "employees" }, { name: "room_id", label: "Room", kind: "reference", reference: "rooms" }]} submit="Save section" onCancel={() => setAdding(null)} onSubmit={(v) => save.mutateAsync(v)} />}
      </Modal>
      <Modal open={klass} onClose={() => setKlass(false)} title="Add a class"><Form fields={[{ name: "name", label: "Name", required: true, half: true, placeholder: "Class 6" }, { name: "level", label: "Order", kind: "integer", required: true, min: -5, max: 15, help: "Class 1 is 1, UKG is 0." }, { name: "stream", label: "Stream", half: true, placeholder: "Science" }]} submit="Add class" onCancel={() => setKlass(false)} onSubmit={(v) => addClass.mutateAsync(v)} /></Modal>
    </>
  );
}

function Teaching() {
  const [{ section: picked }, set] = useFilters({ section: "" });
  const section = useSection(picked);
  const klass = useClassOf(section);
  const { year } = useMe();
  const subjects = useClassSubjects(klass?.id);
  const teachers = useApi<Row[]>("/teachers").data ?? [];
  const current = useApi<Paged>(section ? "/academics/teaching" : null, { section_id: section, academic_year_id: year?.id, page_size: 100 });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const assigned = new Map((current.data?.items ?? []).map((t) => [t.subject_id, t.employee_id]));
  const save = useAction(() => api.put("/setup/teaching", { section_id: section, rows: Object.fromEntries(subjects.map((s) => [s.subject_id, (edits[s.subject_id] ?? assigned.get(s.subject_id)) || null])), ...("class" in edits ? { class_teacher_id: edits.class || null } : {}) }), { done: "Teachers saved", onDone: () => setEdits({}) });
  return (
    <>
      <Toolbar><SectionSelect value={section} onChange={(value) => { set({ section: value }); setEdits({}); }} />{section && <Select aria-label="Class teacher" className="!w-auto" empty="No class teacher" choices={teachers.map((t) => [t.id, `Class teacher: ${t.full_name}`])} value={edits.class ?? klass?.sections.find((s) => s.id === section)?.class_teacher_id ?? ""} onChange={(event) => setEdits({ ...edits, class: event.target.value })} />}{section && <Button look="primary" className="ml-auto" disabled={!Object.keys(edits).length} busy={save.isPending} onClick={() => save.mutate()}>Save</Button>}</Toolbar>
      {!section ? <Empty title="Choose a section">Decide who teaches each subject. The timetable, marks entry and courses all follow this.</Empty> : (
        <Load query={current}>{() => (
          <DataTable label="Teachers by subject" rows={subjects} keyOf={(s) => s.subject_id} columns={[
            { key: "name", label: "Subject", render: (s) => <span className="flex items-center gap-2"><span aria-hidden className="size-2.5 rounded-[2px]" style={{ background: s.color }} />{s.name}{s.is_optional && <Tag>Optional</Tag>}</span> }, { key: "periods_per_week", label: "Periods a week", num: true },
            { key: "teacher", label: "Teacher", render: (s) => <Select aria-label={`Teacher of ${s.name}`} className="sm:!w-64" empty="Nobody yet" choices={teachers.map((t) => [t.id, t.full_name])} value={edits[s.subject_id] ?? assigned.get(s.subject_id) ?? ""} onChange={(event) => setEdits({ ...edits, [s.subject_id]: event.target.value })} /> },
          ]} empty={<Empty title="This class has no subjects yet" />} />
        )}</Load>
      )}
    </>
  );
}

function ClassSubjects() {
  const [klass, setKlass] = useState("");
  return (
    <>
      <Toolbar><ClassSelect value={klass} onChange={setKlass} all="Every class" /></Toolbar>
      <Register key={klass} resource="class_subjects" params={klass ? { class_id: klass, page_size: 100 } : {}} />
    </>
  );
}

function OptionalSubjects() {
  const [section, setSection] = useState("");
  const klass = useClassOf(section);
  const optional = useClassSubjects(klass?.id).filter((s) => s.is_optional);
  const roster = useApi<Row[]>(section ? "/academics/optional-subjects" : null, { section_id: section });
  const [chosen, setChosen] = useState<Record<string, string[]>>({});
  const save = useAction(({ id, ids }: { id: string; ids: string[] }) => api.put("/academics/optional-subjects", { student_id: id, class_subject_ids: ids }), { done: "Saved" });
  return (
    <>
      <Toolbar><SectionSelect value={section} onChange={setSection} /></Toolbar>
      {!section ? <Empty title="Choose a section">Set which optional subjects each student takes. Marks sheets include only the students who take the subject.</Empty> : !optional.length ? <Empty title={`${klass?.name} has no optional subjects`}>Mark a subject as optional under “Subjects by class”.</Empty> : (
        <DataTable label="Optional subjects" rows={roster.data} error={roster.error} columns={[
          { key: "full_name", label: "Student" },
          ...optional.map((s) => ({ key: s.subject_id, label: s.name, render: (r: Row) => { const has = chosen[r.id] ?? r.optional ?? []; return <Tick label={<span className="sr-only">{s.name}</span>} checked={has.includes(s.class_subject_id)} onChange={(event) => { const ids = event.target.checked ? [...has, s.class_subject_id] : has.filter((x: string) => x !== s.class_subject_id); setChosen({ ...chosen, [r.id]: ids }); save.mutate({ id: r.id, ids }); }} />; } })),
        ]} />
      )}
    </>
  );
}

function Years() {
  const confirm = useConfirm();
  const { can, reload } = useSession();
  const current = useAction((id: string) => api.post(`/academics/years/${id}/make-current`), { done: "The school is now working in this year", onDone: () => void reload() });
  return <Register resource="academic_years" rowActions={(y) => (y.is_current || !can("academics.write") ? [] : [{ label: "Make this the current year", onSelect: async () => (await confirm({ title: `Work in ${y.name}?`, body: "Attendance, fees, exams and timetables switch to this year for everyone. You can switch back.", action: "Make it current" })) && current.mutate(y.id) }])} />;
}

// Marks and pass rules ------------------------------------------------------------------------------------------

export const EVIDENCE: Record<string, { tone: "good" | "warn" | "note"; title: string; body: string }> = {
  official: { tone: "good", title: "Read from the board's own document", body: "Check it against this year's circular before results are published." },
  secondary: { tone: "warn", title: "Taken from other published sources", body: "We could not read the board's own document. Confirm every number with your board before you use it." },
  starter: { tone: "warn", title: "A general starting point", body: "These are common values, not your board's rules. Set them from your board's circular before you use them." },
};

function Policies() {
  const query = useApi<Row[]>("/academics/policies");
  const boards = useApi<Row[]>("/boards");
  const { school } = useMe();
  const { can } = useSession();
  const [editing, setEditing] = useState<Row | null>(null);
  const [board, setBoard] = useState(false);
  const confirm = useConfirm();
  const apply = useAction((code: string) => api.post("/academics/apply-board", { board_code: code }), { done: "Rules replaced", onDone: () => setBoard(false) });
  const name = boards.data?.find((b) => b.code === school?.board_code)?.name;
  return (
    <>
      <Toolbar><p className="min-w-0 flex-1 text-soft">{name ? `Based on ${name}. ` : ""}Every number here can be changed. Satrika isn't approved by or connected with any board.</p>{can("academics.write") && <Button onClick={() => setBoard(true)}>Start again from a board</Button>}</Toolbar>
      <Load query={query}>
        {(rows) => (
          <ul className="divide-y divide-rule">
            {rows.map((p) => {
              const r = p.rules;
              return (
                <li key={p.id} className="grid gap-3 px-4 py-4 lg:grid-cols-[230px_minmax(0,1fr)_auto]">
                  <div><h3>{p.name}</h3><p className="text-soft">{p.classes.length ? p.classes.join(", ") : "Not used by any class"}</p>{p.is_customised && <Tag tone="note">Changed by your school</Tag>}</div>
                  <div className="space-y-1">
                    <p><span className="text-soft">Marks:</span> {r.components.map((c: Row) => `${c.name} ${count(Number(c.max))}`).join(", ")}</p>
                    <p><span className="text-soft">Grades:</span> {r.bands.map((b: Row) => `${b.grade} from ${count(Number(b.from_percent))}%`).join(", ")}</p>
                    <p><span className="text-soft">To pass:</span> {count(Number(r.passing.subject_percent))}% in each subject{r.passing.aggregate_percent ? `, ${count(Number(r.passing.aggregate_percent))}% overall` : ""}. {count(Number(r.attendance.min_percent))}% attendance.</p>
                    {p.origin && !p.is_customised && <p className="text-xs"><Tag tone={EVIDENCE[p.origin.evidence]?.tone}>{EVIDENCE[p.origin.evidence]?.title}</Tag> <span className="text-soft">{p.origin.source}</span></p>}
                  </div>
                  {can("academics.write") && <div><Button small onClick={() => setEditing(p)}>Change</Button></div>}
                </li>
              );
            })}
          </ul>
        )}
      </Load>
      <Drawer wide open={editing !== null} onClose={() => setEditing(null)} title={editing?.name ?? ""}>{editing && <RuleEditor policy={editing} onDone={() => setEditing(null)} />}</Drawer>
      <Modal open={board} onClose={() => setBoard(false)} title="Start again from a board">
        <Form danger fields={[{ name: "board_code", label: "Board", kind: "choice", required: true, choices: boards.data?.map((b) => [b.code, `${b.name}${b.evidence === "starter" ? " (starter values)" : ""}`]) ?? [], default: school?.board_code }]} submit="Replace the rules" onCancel={() => setBoard(false)} onSubmit={async (v) => { if (await confirm({ title: "Replace every rule?", body: "Changes your school made to marks, grades and pass rules will be lost. Published results don't change.", action: "Replace", danger: true })) await apply.mutateAsync(v.board_code); }} />
      </Modal>
    </>
  );
}

function RuleEditor({ policy, onDone }: { policy: Row; onDone: () => void }) {
  const [rules, setRules] = useState<Row>(() => structuredClone(policy.rules));
  const [name, setName] = useState<string>(policy.name);
  const save = useAction(() => api.put(`/academics/policies/${policy.id}`, { name, rules }), { done: "Rules saved. They apply to results published from now on.", onDone });
  const set = (path: string, value: unknown) => {
    const next = structuredClone(rules);
    const keys = path.split(".");
    keys.slice(0, -1).reduce((at: any, key) => at[key], next)[keys.at(-1) as string] = value;
    setRules(next);
  };
  const number = (text: string) => (text === "" ? null : Number(text));
  const rows = (key: string, blank: Row, cells: [string, string, string][]) => (
    <>
      <table className="grid-table"><thead><tr>{cells.map(([, label]) => <th key={label}>{label}</th>)}<th><span className="sr-only">Remove</span></th></tr></thead>
        <tbody>{rules[key].map((row: Row, i: number) => <tr key={i}>{cells.map(([field, label, kind]) => <td key={field} className="!px-1.5 !py-1"><Input aria-label={`${label}, row ${i + 1}`} inputMode={kind === "number" ? "decimal" : undefined} value={row[field] ?? ""} onChange={(event) => set(`${key}.${i}.${field}`, kind === "number" ? number(event.target.value) : event.target.value)} /></td>)}<td className="!px-1 !py-1"><Button small look="quiet" aria-label={`Remove row ${i + 1}`} icon={<X size={14} />} onClick={() => setRules({ ...rules, [key]: rules[key].filter((_: Row, n: number) => n !== i) })} /></td></tr>)}</tbody></table>
      <Button small look="quiet" className="mx-1.5 mt-1" icon={<Plus size={13} weight="bold" />} onClick={() => setRules({ ...rules, [key]: [...rules[key], blank] })}>Add a row</Button>
    </>
  );
  const parts: [string, string, string][] = [["code", "Code", ""], ["name", "Name", ""], ["max", "Marks", "number"], ["min_percent", "Must score %", "number"]];
  const small = (path: string, label: string, help?: string) => { const value = path.split(".").reduce((at: any, key) => at?.[key], rules); return <label className="block"><span className="mb-1 block font-medium">{label}</span><Input inputMode="decimal" value={value ?? ""} onChange={(event) => set(path, number(event.target.value))} />{help && <span className="mt-1 block text-xs text-soft">{help}</span>}</label>; };
  const evidence = policy.origin && EVIDENCE[policy.origin.evidence];
  return (
    <div className="space-y-6 px-5 pb-24">
      {evidence && <Notice tone={evidence.tone} title={evidence.title}>{evidence.body} {policy.origin.source} {policy.origin.url && <a href={policy.origin.url} target="_blank" rel="noopener noreferrer" className="font-medium underline">Source</a>}</Notice>}
      <label className="block max-w-sm"><span className="mb-1 block font-medium">Name</span><Input value={name} onChange={(event) => setName(event.target.value)} /></label>
      <section><h3 className="mb-1">How marks are divided</h3>{rows("components", { code: "", name: "", max: 0, min_percent: null }, parts)}</section>
      <section><h3 className="mb-1">For subjects with practicals</h3>{rows("practical_components", { code: "", name: "", max: 0, min_percent: null }, parts)}</section>
      <section><h3 className="mb-1">Grades</h3>{rows("bands", { grade: "", from_percent: 0, points: null }, [["grade", "Grade", ""], ["from_percent", "From %", "number"], ["points", "Points", "number"]])}</section>
      <section className="grid gap-4 sm:grid-cols-3">
        {small("passing.subject_percent", "Pass mark in a subject, %")}{small("passing.aggregate_percent", "Pass mark overall, %", "Leave empty if there isn't one.")}{small("passing.min_subjects", "Subjects that must be passed", "Leave empty for all.")}
        {small("passing.compartment_subjects", "Second chance up to", "Number of failed subjects.")}{small("attendance.min_percent", "Attendance needed, %")}{small("attendance.condone_percent", "Can be excused down to, %")}
      </section>
      <section className="grid gap-1 sm:grid-cols-2">
        <Tick label="Show marks on report cards" checked={rules.show_marks} onChange={(event) => set("show_marks", event.target.checked)} /><Tick label="Show rank in the section" checked={rules.show_rank} onChange={(event) => set("show_rank", event.target.checked)} />
        <Tick label="Promotion needs a pass" checked={rules.promotion.requires_pass} onChange={(event) => set("promotion.requires_pass", event.target.checked)} /><Tick label="Promotion needs the attendance" checked={rules.promotion.requires_attendance} onChange={(event) => set("promotion.requires_attendance", event.target.checked)} />
      </section>
      <section className="grid gap-4 sm:grid-cols-2">
        <label><span className="mb-1 block font-medium">Areas graded outside marks</span><textarea className="control" rows={4} value={rules.co_scholastic.areas.join("\n")} onChange={(event) => set("co_scholastic.areas", event.target.value.split("\n"))} /><span className="mt-1 block text-xs text-soft">One on each line.</span></label>
        <label><span className="mb-1 block font-medium">Grades for those areas</span><textarea className="control" rows={4} value={rules.co_scholastic.grades.join("\n")} onChange={(event) => set("co_scholastic.grades", event.target.value.split("\n"))} /><span className="mt-1 block text-xs text-soft">Best first, one on each line.</span></label>
      </section>
      <div className="fixed right-0 bottom-0 flex w-full justify-end gap-2 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><Button onClick={onDone}>Cancel</Button><Button look="primary" busy={save.isPending} onClick={() => save.mutate()}>Save rules</Button></div>
    </div>
  );
}

// Syllabus, lesson plans and calendar ------------------------------------------------------------------------------

const PROGRESS: [string, string][] = [["not_started", "Not started"], ["in_progress", "In progress"], ["completed", "Completed"]];

export function Syllabus() {
  const [picked, set] = useFilters({ section: "", subject: "" });
  const { portal } = useMe();
  const { can } = useSession();
  const mine = useApi<Row[]>(portal === "teacher" ? "/academics/my-teaching" : null);
  const own = mine.data?.[0];
  const first = useSection(picked.section);
  const section = portal === "teacher" ? picked.section || own?.section_id || "" : first;
  const klass = useClassOf(section);
  const all = useClassSubjects(portal === "teacher" ? null : klass?.id);
  const subject = picked.subject || (portal === "teacher" ? own?.subject_id : all[0]?.subject_id) || "";
  const pairs = mine.data?.map((t) => [`${t.section_id}|${t.subject_id}`, `${t.section}, ${t.subject}`] as [string, string]) ?? [];
  const query = useApi(section && subject ? "/academics/syllabus" : null, { section_id: section, subject_id: subject });
  const move = useAction(({ id, status }: Row) => api.put(`/academics/syllabus/${id}/progress`, { section_id: section, status, completed_on: status === "completed" ? today() : null }), { done: "Saved" });
  return (
    <Page title="Syllabus" intro="What each section has covered, against the plan.">
      <Tabbed tabs={[
        { key: "progress", label: "Progress", content: () => (
          <>
            <Toolbar>
              {portal === "teacher" ? <Select aria-label="Section and subject" className="!w-auto" empty="Choose a section and subject" choices={pairs} value={section && subject ? `${section}|${subject}` : ""} onChange={(event) => { const [a, b] = event.target.value.split("|"); set({ section: a ?? "", subject: b ?? "" }); }} /> : <><SectionSelect value={section} onChange={(value) => set({ section: value, subject: "" })} /><Select aria-label="Subject" className="!w-auto" empty="Choose a subject" choices={all.map((s) => [s.subject_id, s.name])} value={subject} onChange={(event) => set({ subject: event.target.value })} /></>}
            </Toolbar>
            {!section || !subject ? <Empty title="Choose a section and subject" /> : (
              <Load query={query}>{({ units: rows, percent: covered }) => {
                const done = rows.filter((u: Row) => u.status === "completed").length;
                return !rows.length ? <Empty title="No units in this syllabus yet">{can("academics.write") ? "Add units under “Units”, in teaching order." : "The academic office adds the units. You mark them off as you teach."}</Empty> : (
                  <>
                    <div className="flex items-center gap-4 px-4 py-4"><span className="w-56"><Meter label="Syllabus covered" value={covered} /></span><span>{done} of {plural(rows.length, "unit")} completed</span></div>
                    <DataTable label="Syllabus units" rows={rows} columns={[{ key: "title", label: "Unit" }, { key: "term", label: "Term" }, { key: "planned_periods", label: "Periods", num: true, minor: true }, { key: "completed_on", label: "Finished", minor: true, render: (u) => date(u.completed_on) }, { key: "status", label: "Progress", render: (u) => (can("academics.plan", "academics.write") ? <Select aria-label={`Progress of ${u.title}`} choices={PROGRESS} value={u.status ?? "not_started"} onChange={(event) => move.mutate({ id: u.id, status: event.target.value })} /> : <Status value={u.status} />) }]} />
                  </>
                );
              }}</Load>
            )}
          </>
        ) },
        { key: "units", label: "Units", hidden: !can("academics.write"), content: () => <Register resource="syllabus_units" /> },
      ]} />
    </Page>
  );
}

export function LessonPlans() {
  const { employee_id, year, portal } = useMe();
  const { can } = useSession();
  const review = useAction(({ id, decision }: Row) => api.post(`/academics/lesson-plans/${id}/review`, { decision, note: "" }), { done: (_, v) => (v.decision === "approved" ? "Plan approved" : "Plan returned to the teacher") });
  return (
    <Page title="Lesson plans" intro={portal === "teacher" ? "Plan the week, then submit it for review." : "Plans submitted by teachers."}>
      <Sheet><Register
        resource="lesson_plans" columns={["title", "section_id", "subject_id", "week_start", "status", "employee_id"]} addLabel="Write a plan" show={{ week_start: (p) => `Week of ${dayMonth(p.week_start)}` }}
        fixed={portal === "teacher" && employee_id && year ? { employee_id, academic_year_id: year.id } : {}}
        change={{ status: { choices: portal === "teacher" ? [["draft", "Keep as draft"], ["submitted", "Submit for review"]] : undefined } }}
        rowActions={(p) => (can("academics.write") && p.status === "submitted" ? [{ label: "Approve", onSelect: () => review.mutate({ id: p.id, decision: "approved" }) }, { label: "Return for changes", onSelect: () => review.mutate({ id: p.id, decision: "returned" }) }] : [])}
      /></Sheet>
    </Page>
  );
}

const KIND_LOOK: Record<string, string> = { holiday: "text-good", vacation: "text-good", exam: "text-bad", event: "text-note" };

/** The school year as a list by month. Shared by staff, parents and students. */
export function CalendarList({ rows }: { rows: Row[] }) {
  if (!rows.length) return <Empty title="Nothing in the calendar yet" />;
  const months = [...new Set(rows.map((r) => r.starts_on.slice(0, 7)))].sort();
  return (
    <div className="divide-y divide-rule">
      {months.map((month) => (
        <section key={month} className="grid gap-x-6 px-4 py-4 sm:grid-cols-[170px_minmax(0,1fr)]">
          <h3 className={cx("mb-1", month === today().slice(0, 7) && "text-brand")}>{monthYear(`${month}-01`)}</h3>
          <ul>{rows.filter((r) => r.starts_on.startsWith(month)).map((r) => <li key={r.id} className={cx("flex gap-4 py-1", r.ends_on < today() && "text-soft")}><span className="w-32 flex-none tabular-nums">{r.ends_on === r.starts_on ? dayMonth(r.starts_on) : `${dayMonth(r.starts_on)} to ${dayMonth(r.ends_on)}`}</span><span className="min-w-0"><span className="font-medium">{r.title}</span> <span className={cx("text-xs font-medium", KIND_LOOK[r.kind] ?? "text-soft")}>{words(r.kind)}</span>{r.staff_only && <Tag>Staff only</Tag>}{r.description && <span className="block text-soft">{r.description}</span>}</span></li>)}</ul>
        </section>
      ))}
    </div>
  );
}

export function Calendar() {
  const { can } = useSession();
  const list = useApi<Paged>("/academics/calendar", { page_size: 200, sort: "starts_on" });
  return (
    <Page title="Calendar" intro={longDate(today())}>
      <Tabbed tabs={[
        { key: "year", label: "Year", content: () => <Load query={list}>{(d) => <CalendarList rows={d.items} />}</Load> },
        { key: "edit", label: "Edit dates", hidden: !can("academics.write"), content: () => <Register resource="calendar" addLabel="Add a date" /> },
      ]} />
    </Page>
  );
}

