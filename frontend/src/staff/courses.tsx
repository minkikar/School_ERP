import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { ago, count, dateTime, percent, plural, words } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Figures, Load, Meter, Person, Status, Tag, cx } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { type FieldSpec, Form, Input, SearchBox, Select, Textarea } from "../ui/form";
import { ArrowLeft, CaretDown, CaretUp, Lock, Paperclip, PlayCircle, Plus, PushPin, TextAlignLeft, X } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Attachments } from "./attachments";
import { AssignmentForm } from "./assignments";
import { QuizForm } from "./quizzes";
import { useSections } from "./pickers";

const CATEGORY: [string, string][] = [["subject", "Subject"], ["revision", "Revision"], ["skill", "Skill"], ["club", "Club"], ["staff_training", "Staff training"]];

/** The coloured strip identifies the subject everywhere it appears, in the timetable as well as here. */
export function CourseCard({ course, to, children }: { course: Row; to: string; children: React.ReactNode }) {
  const navigate = useNavigate();
  return (
    <li className="flex flex-col bg-paper" style={{ borderTop: `5px solid ${course.color ?? "var(--color-ink)"}` }}>
      <button type="button" onClick={() => navigate(to)} className="flex flex-1 flex-col px-4 pt-3 pb-4 text-left hover:bg-canvas">
        <span className="text-lg font-semibold">{course.title}</span>
        <span className="mb-3 text-soft">{[course.subject, course.teacher].filter(Boolean).join(", ")}</span>
        <span className="mt-auto block w-full">{children}</span>
      </button>
    </li>
  );
}

export default function Courses() {
  const { can } = useSession();
  const navigate = useNavigate();
  const [{ q, status }, set] = useFilters({ q: "", status: "" });
  const query = useApi<Row[]>("/courses", { q, status }, { keep: true });
  const [adding, setAdding] = useState(false);
  const add = useAction((v: Row) => api.post<Row>("/courses", v), { done: "Course created as a draft", onDone: (c) => navigate(`/app/courses/${c.id}`), quiet: true });
  return (
    <Page title="Courses" actions={can("lms.author") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setAdding(true)}>New course</Button>}>
      <Toolbar><SearchBox className="min-w-44 flex-1 sm:max-w-xs" label="Search courses" value={q} onChange={(value) => set({ q: value })} /><Select aria-label="Status" className="!w-auto" empty="Every status" choices={["draft", "published", "archived"]} value={status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
      <Load query={query} rows={6}>{(rows) => !rows.length ? <Sheet><Empty title={q || status ? "No course matches" : "No courses yet"} action={can("lms.author") && <Button look="primary" onClick={() => setAdding(true)}>Create a course</Button>}>A course holds lessons, assignments, tests, marks and discussions for one or more sections.</Empty></Sheet> : <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">{rows.map((c) => <CourseCard key={c.id} course={c} to={`/app/courses/${c.id}`}><span className="flex items-center justify-between gap-3 text-soft"><span>{plural(c.lessons, "lesson")}, {plural(c.students, "student")}</span><Status value={c.status} /></span></CourseCard>)}</ul>}</Load>
      <Drawer open={adding} onClose={() => setAdding(false)} title="New course"><CourseForm onSubmit={(v) => add.mutateAsync(v)} onCancel={() => setAdding(false)} submit="Create course" /></Drawer>
    </Page>
  );
}

function CourseForm({ value, onSubmit, onCancel, submit }: { value?: Row; onSubmit: (v: Row) => Promise<unknown>; onCancel: () => void; submit: string }) {
  const { portal, employee_id } = useMe();
  const sections = useSections();
  const fields: FieldSpec[] = [
    { name: "title", label: "Title", required: true, max_length: 160, placeholder: "Science, Class 10 A" }, { name: "summary", label: "Summary", kind: "long_text", max_length: 1000 },
    { name: "category", label: "Type", kind: "choice", required: true, default: "subject", choices: CATEGORY }, { name: "subject_id", label: "Subject", kind: "reference", reference: "subjects" },
    ...(portal === "teacher" ? [] : [{ name: "teacher_id", label: "Teacher", kind: "reference", reference: "employees", required: true } as FieldSpec]),
    { name: "audience", label: "Who takes it", kind: "choice", required: true, default: "section", choices: [["section", "Whole sections"], ["selected", "Students I choose"]] },
    { name: "section_ids", label: "Sections", kind: "checks", choices: sections, required: true, when: (v) => v.audience === "section" },
  ];
  return <Form values={value} fields={fields} submit={submit} onCancel={onCancel} onSubmit={(v) => onSubmit({ section_ids: [], ...v, class_id: value?.class_id ?? null, teacher_id: v.teacher_id ?? value?.teacher_id ?? employee_id })} />;
}

export function CoursePage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const navigate = useNavigate();
  const query = useApi(`/courses/${id}`);
  const [editing, setEditing] = useState(false);
  const confirm = useConfirm();
  const save = useAction((v: Row) => api.put(`/courses/${id}`, v), { done: "Course saved", onDone: () => setEditing(false), quiet: true });
  const move = useAction((status: string) => api.post(`/courses/${id}/status`, { status }), { done: (_, status) => ({ published: "Course published. Students can see it.", draft: "Course hidden from students", archived: "Course archived" })[status as "draft"] });
  const remove = useAction(() => api.delete(`/courses/${id}`), { done: "Course deleted", onDone: () => navigate("/app/courses") });
  const write = can("lms.author");
  return (
    <Load query={query} rows={8}>
      {(c) => (
        <Page title={c.title} back={{ to: "/app/courses", label: "Courses" }} intro={<span className="flex flex-wrap items-center gap-3"><span>{[c.subject, c.teacher, plural(c.students, "student")].filter(Boolean).join(", ")}</span><Status value={c.status} /></span>}
          actions={write && <>{c.status === "draft" && <Button look="primary" onClick={() => move.mutate("published")}>Publish</Button>}<Menu trigger={(show) => <Button onClick={show}>More</Button>} items={[{ label: "Edit details", onSelect: () => setEditing(true) }, c.status === "published" && { label: "Hide from students", onSelect: () => move.mutate("draft") }, c.status !== "archived" && { label: "Archive", onSelect: () => move.mutate("archived") }, c.status === "archived" && { label: "Bring back", onSelect: () => move.mutate("published") }, { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${c.title}?`, body: "Students lose access to it.", action: "Delete", danger: true })) && remove.mutate() }]} /></>}>
          <Tabbed tabs={[
            { key: "lessons", label: "Lessons", content: () => <Lessons course={c} canWrite={write} /> },
            { key: "assignments", label: "Assignments", content: () => <CourseAssignments course={c} canWrite={write} /> },
            { key: "quizzes", label: "Tests", content: () => <Quizzes course={c} canWrite={write} /> },
            { key: "gradebook", label: "Gradebook", content: () => <Gradebook course={c} canWrite={can("lms.grade")} /> },
            { key: "discussions", label: "Discussions", content: () => <Discussions courseId={id} /> },
            { key: "students", label: "Students", content: () => <Students course={c} canWrite={write} /> },
          ]} />
          <Drawer open={editing} onClose={() => setEditing(false)} title="Edit course"><CourseForm value={c} submit="Save course" onCancel={() => setEditing(false)} onSubmit={(v) => save.mutateAsync(v)} /></Drawer>
        </Page>
      )}
    </Load>
  );
}

// Lessons -----------------------------------------------------------------------------------------------------------

export const LESSON_ICON: Record<string, typeof PlayCircle> = { text: TextAlignLeft, video: PlayCircle, document: Paperclip, link: Paperclip };

function Lessons({ course, canWrite }: { course: Row; canWrite: boolean }) {
  const [editing, setEditing] = useState<{ unit: Row; lesson?: Row } | null>(null);
  const [naming, setNaming] = useState<Row | "new" | null>(null);
  const confirm = useConfirm();
  const everything: Row[] = course.units.flatMap((u: Row) => u.lessons);
  const unit = useAction((v: Row) => (naming === "new" ? api.post(`/courses/${course.id}/units`, v) : api.patch(`/course-units/${(naming as Row).id}`, v)), { done: "Unit saved", onDone: () => setNaming(null), quiet: true });
  const removeUnit = useAction((id: string) => api.delete(`/course-units/${id}`), { done: "Unit deleted" });
  const removeLesson = useAction((id: string) => api.delete(`/lessons/${id}`), { done: "Lesson deleted" });
  const order = useAction((ids: string[]) => api.put(`/courses/${course.id}/lesson-order`, { ids }), {});
  const shift = (id: string, by: number) => { const ids = everything.map((l) => l.id); const at = ids.indexOf(id); const to = at + by; if (to < 0 || to >= ids.length) return; [ids[at], ids[to]] = [ids[to], ids[at]]; order.mutate(ids); };
  return (
    <>
      {!course.units.length && <Empty title="No lessons yet" action={canWrite && <Button look="primary" onClick={() => setNaming("new")}>Add the first unit</Button>}>Group lessons into units, such as chapters.</Empty>}
      <ol className="divide-y divide-line">
        {course.units.map((u: Row) => (
          <li key={u.id} className="px-4 py-4">
            <div className="flex items-center justify-between gap-3"><h3>{u.title}</h3>{canWrite && <span className="flex items-center gap-1"><Button small icon={<Plus size={13} weight="bold" />} onClick={() => setEditing({ unit: u })}>Lesson</Button><Menu label={`Actions for ${u.title}`} items={[{ label: "Rename", onSelect: () => setNaming(u) }, { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${u.title}?`, body: "Its lessons are deleted too.", action: "Delete", danger: true })) && removeUnit.mutate(u.id) }]} /></span>}</div>
            <ul className="mt-1">{u.lessons.map((l: Row) => { const Icon = LESSON_ICON[l.kind] ?? TextAlignLeft; return (
              <li key={l.id} className="flex items-center gap-3 border-b border-rule py-2 last:border-0">
                <Icon aria-hidden size={18} className="flex-none text-soft" />
                <button type="button" disabled={!canWrite} className="min-w-0 flex-1 text-left" onClick={() => setEditing({ unit: u, lesson: l })}><span className="font-medium">{l.title}</span><span className="block text-xs text-soft">{plural(l.minutes, "minute")}{l.prerequisite && <>, opens after “{l.prerequisite}”</>}</span></button>
                {!l.is_published && <Tag>Hidden</Tag>}
                {canWrite && <span className="flex items-center"><Button small look="quiet" aria-label={`Move ${l.title} up`} icon={<CaretUp size={14} />} onClick={() => shift(l.id, -1)} /><Button small look="quiet" aria-label={`Move ${l.title} down`} icon={<CaretDown size={14} />} onClick={() => shift(l.id, 1)} /><Menu label={`Actions for ${l.title}`} items={[{ label: "Edit", onSelect: () => setEditing({ unit: u, lesson: l }) }, { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${l.title}?`, action: "Delete", danger: true })) && removeLesson.mutate(l.id) }]} /></span>}
              </li>
            ); })}{!u.lessons.length && <li className="py-2 text-soft">No lessons in this unit yet.</li>}</ul>
          </li>
        ))}
      </ol>
      {canWrite && course.units.length > 0 && <div className="border-t border-rule px-4 py-3"><Button icon={<Plus size={14} weight="bold" />} onClick={() => setNaming("new")}>Add a unit</Button></div>}
      <Modal open={naming !== null} onClose={() => setNaming(null)} title={naming === "new" ? "Add a unit" : "Rename unit"}>{naming && <Form values={naming === "new" ? null : naming} fields={[{ name: "title", label: "Title", required: true, max_length: 160 }]} submit="Save unit" onCancel={() => setNaming(null)} onSubmit={(v) => unit.mutateAsync(v)} />}</Modal>
      <Drawer wide open={editing !== null} onClose={() => setEditing(null)} title={editing?.lesson ? "Edit lesson" : "New lesson"}>{editing && <LessonForm course={course} unit={editing.unit} lesson={editing.lesson} others={everything.filter((l) => l.id !== editing.lesson?.id)} onDone={() => setEditing(null)} />}</Drawer>
    </>
  );
}

function LessonForm({ course, unit, lesson, others, onDone }: { course: Row; unit: Row; lesson?: Row; others: Row[]; onDone: () => void }) {
  const save = useAction((v: Row) => (lesson ? api.put(`/lessons/${lesson.id}`, v) : api.post(`/courses/${course.id}/lessons`, v)), { done: "Lesson saved", onDone, quiet: true });
  return (
    <>
      <Form values={lesson ? { ...lesson, unit_id: unit.id } : { unit_id: unit.id }} fields={[
        { name: "title", label: "Title", required: true, max_length: 200 },
        { name: "kind", label: "Type", kind: "choice", required: true, default: "text", choices: [["text", "Reading"], ["video", "Video"], ["document", "Document"], ["link", "Link"]] }, { name: "minutes", label: "About how many minutes", kind: "integer", min: 1, max: 600, required: true, default: 10 },
        { name: "url", label: "Address", kind: "url", placeholder: "https://", required: true, when: (v) => v.kind === "link", help: "Opens in a new tab." },
        { name: "url", label: "Video address", kind: "url", placeholder: "https://", when: (v) => v.kind === "video", help: "Or upload a file below. YouTube videos play in a privacy-friendly player." },
        { name: "file_id", label: "File", kind: "file", fileKind: "learning", when: (v) => v.kind === "document" || v.kind === "video" },
        { name: "body", label: "Text", kind: "long_text", help: "Leave a blank line between paragraphs." },
        { name: "unit_id", label: "Unit", kind: "choice", required: true, choices: course.units.map((u: Row) => [u.id, u.title]) }, { name: "prerequisite_id", label: "Opens after", kind: "choice", choices: others.map((l) => [l.id, l.title]), help: "Leave empty to keep it open." },
        { name: "is_published", label: "Students can see it", kind: "boolean", default: true },
      ]} submit="Save lesson" onCancel={onDone} onSubmit={(v) => save.mutateAsync({ url: "", file_id: null, ...v, prerequisite_id: v.prerequisite_id ?? null })} />
      {lesson && <section className="border-t border-line"><h3 className="px-5 pt-4">Files for students</h3><Attachments entity="lessons" id={lesson.id} kind="learning" canWrite empty="No files yet" /></section>}
    </>
  );
}

// Course tabs ---------------------------------------------------------------------------------------------------------

function CourseAssignments({ course, canWrite }: { course: Row; canWrite: boolean }) {
  const query = useApi<Row[]>("/assignments", { course_id: course.id });
  const [adding, setAdding] = useState(false);
  return (
    <>
      {canWrite && <Toolbar><span className="ml-auto"><Button look="primary" icon={<Plus size={14} weight="bold" />} onClick={() => setAdding(true)}>New assignment</Button></span></Toolbar>}
      <DataTable label="Assignments" rows={query.data} error={query.error} to={(a) => `/app/assignments/${a.id}`} columns={[{ key: "title", label: "Assignment", render: (a) => <span className="font-medium">{a.title}<span className="block text-xs font-normal text-soft">{words(a.kind)}, {count(a.max_marks)} marks</span></span> }, { key: "due_at", label: "Due", render: (a) => dateTime(a.due_at) }, { key: "handed_in", label: "Handed in", num: true, render: (a) => `${a.handed_in} of ${a.students}` }, { key: "to_grade", label: "To grade", num: true, render: (a) => (a.to_grade ? <span className="font-semibold">{a.to_grade}</span> : "0") }, { key: "status", label: "Status", render: (a) => <Status value={a.status} /> }]} empty={<Empty title="No assignments yet" />} />
      <Drawer open={adding} onClose={() => setAdding(false)} title="New assignment"><AssignmentForm course={course.id} onDone={() => setAdding(false)} /></Drawer>
    </>
  );
}

function Quizzes({ course, canWrite }: { course: Row; canWrite: boolean }) {
  const query = useApi<Row[]>(`/courses/${course.id}/quizzes`);
  const [adding, setAdding] = useState(false);
  return (
    <>
      {canWrite && <Toolbar><span className="ml-auto"><Button look="primary" icon={<Plus size={14} weight="bold" />} onClick={() => setAdding(true)}>New test</Button></span></Toolbar>}
      <DataTable label="Tests" rows={query.data} error={query.error} to={(q) => `/app/quizzes/${q.id}`} columns={[{ key: "title", label: "Test", render: (q) => <span className="font-medium">{q.title}<span className="block text-xs font-normal text-soft">{q.kind === "online_exam" ? "Online examination" : "Quiz"}, {plural(q.questions, "question")}{q.minutes && `, ${q.minutes} min`}</span></span> }, { key: "closes_at", label: "Open until", render: (q) => (q.closes_at ? dateTime(q.closes_at) : "Any time") }, { key: "taken", label: "Taken", num: true, render: (q) => `${q.taken} of ${course.students}` }, { key: "to_grade", label: "To grade", num: true }, { key: "status", label: "Status", render: (q) => <Status value={q.status} /> }]} empty={<Empty title="No tests yet">Build one from a question bank. Most questions are marked by themselves.</Empty>} />
      <Drawer open={adding} onClose={() => setAdding(false)} title="New test"><QuizForm course={course.id} onDone={() => setAdding(false)} /></Drawer>
    </>
  );
}

function Students({ course, canWrite }: { course: Row; canWrite: boolean }) {
  const query = useApi(`/courses/${course.id}/analytics`);
  const enrolled = useApi<Row[]>(canWrite && course.audience === "selected" ? `/courses/${course.id}/students` : null);
  const [choosing, setChoosing] = useState(false);
  const save = useAction((v: Row) => api.put(`/courses/${course.id}/students`, v), { done: "Students saved", onDone: () => setChoosing(false), quiet: true });
  return (
    <Load query={query}>
      {(d) => (
        <>
          <Figures items={[{ label: "Average progress", value: percent(d.average_progress) }, { label: "Average grade", value: percent(d.average_grade) }, { label: "Work handed in", value: percent(d.handed_in_percent) }, { label: "May need support", value: count(d.support) }]} />
          {course.audience === "selected" && canWrite && <Toolbar><Button onClick={() => setChoosing(true)}>Choose students</Button></Toolbar>}
          <DataTable label="Students" rows={d.students} to={(s) => `/app/students/${s.id}`} columns={[
            { key: "name", label: "Student", render: (s) => <Person name={s.name} detail={`Roll no. ${s.roll_no ?? "–"}`} /> }, { key: "progress", label: "Lessons done", render: (s) => <span className="flex items-center gap-2.5"><span className="w-20 max-sm:hidden"><Meter label={`Lessons done by ${s.name}`} value={s.progress} /></span><span className="tabular-nums">{percent(s.progress)}</span></span> },
            { key: "missing", label: "Work missing", num: true }, { key: "grade", label: "Grade", num: true, render: (s) => percent(s.grade) }, { key: "reasons", label: "Support", render: (s) => (s.needs_support ? <span title={s.reasons.join(". ")}><Tag tone="warn">{s.reasons[0]}</Tag></span> : "–") },
          ]} empty={<Empty title="No students in this course yet" />} />
          <p className="border-t border-rule px-4 py-3 text-soft">“May need support” points to low progress, missing work or falling marks. It is a prompt to talk to the student, not a judgement.</p>
          <Drawer open={choosing} onClose={() => setChoosing(false)} title="Choose students">{enrolled.data && <Form values={{ student_ids: enrolled.data.map((s) => s.id) }} fields={[{ name: "student_ids", label: "Students", kind: "references", reference: "students" }]} submit="Save students" onCancel={() => setChoosing(false)} onSubmit={(v) => save.mutateAsync(v)} />}</Drawer>
        </>
      )}
    </Load>
  );
}

function Gradebook({ course, canWrite }: { course: Row; canWrite: boolean }) {
  const query = useApi(`/courses/${course.id}/gradebook`);
  const [dialog, setDialog] = useState<"weights" | "column" | null>(null);
  const [grade, setGrade] = useState<{ student: Row; item: Row } | null>(null);
  const addItem = useAction((v: Row) => api.post(`/courses/${course.id}/gradebook/items`, v), { done: "Column added", onDone: () => setDialog(null), quiet: true });
  const set = useAction((v: Row) => api.put(`/gradebook-items/${grade?.item.id}/grade`, { ...v, student_id: grade?.student.id }), { done: "Grade saved", onDone: () => setGrade(null), quiet: true });
  return (
    <Load query={query}>
      {(g) => (
        <>
          {canWrite && <Toolbar><span className="text-soft">{g.categories.map((c: Row) => `${c.name} ${percent(c.weight)}`).join(", ")}</span><span className="ml-auto flex gap-2"><Button onClick={() => setDialog("weights")}>Weights</Button><Button onClick={() => setDialog("column")}>Add a column</Button></span></Toolbar>}
          {!g.items.length ? <Empty title="Nothing graded yet">Assignments and tests add their own columns. You can add others, such as class participation.</Empty> : (
            <div className="overflow-x-auto"><table className="grid-table" aria-label="Gradebook">
              <thead><tr><th className="left-0 z-2">Student</th>{g.items.map((i: Row) => <th key={i.id} className="num max-w-36 whitespace-normal">{i.title}<span className="block font-normal">out of {count(i.max_marks)}</span></th>)}<th className="num">Total</th><th>Grade</th></tr></thead>
              <tbody>{g.students.map((s: Row) => <tr key={s.id}><th scope="row" className="sticky left-0 z-1 border-b border-rule bg-paper px-3 py-2 text-left font-medium whitespace-nowrap">{s.name}</th>{g.items.map((i: Row) => { const cell = s.grades[i.id]; const text = cell?.is_excused ? "Excused" : cell?.marks === null || cell?.marks === undefined ? "–" : count(cell.marks); return <td key={i.id} className="num">{canWrite ? <button type="button" title={cell?.feedback || undefined} aria-label={`${i.title} for ${s.name}: ${text}`} onClick={() => setGrade({ student: s, item: i })} className="min-w-12 rounded-sm px-2 py-1 text-right hover:bg-panel">{text}</button> : text}</td>; })}<td className="num font-semibold">{percent(s.total)}</td><td>{s.letter ?? "–"}</td></tr>)}</tbody>
            </table></div>
          )}
          <Modal open={dialog === "column"} onClose={() => setDialog(null)} title="Add a column"><Form fields={[{ name: "title", label: "Title", required: true }, { name: "category_id", label: "Counts under", kind: "choice", required: true, choices: g.categories.map((c: Row) => [c.id, c.name]) }, { name: "max_marks", label: "Out of", kind: "decimal", required: true, min: 1, default: 10 }]} submit="Add column" onCancel={() => setDialog(null)} onSubmit={(v) => addItem.mutateAsync(v)} /></Modal>
          <Modal open={grade !== null} onClose={() => setGrade(null)} title={grade ? `${grade.student.name}, ${grade.item.title}` : ""}>{grade && <Form values={grade.student.grades[grade.item.id]} fields={[{ name: "marks", label: `Marks out of ${count(grade.item.max_marks)}`, kind: "decimal", min: 0, max: grade.item.max_marks }, { name: "is_excused", label: "Excused, doesn't count", kind: "boolean" }, { name: "feedback", label: "Feedback", kind: "long_text", max_length: 1000 }]} submit="Save grade" onCancel={() => setGrade(null)} onSubmit={(v) => set.mutateAsync({ marks: null, ...v })} />}</Modal>
          <Drawer open={dialog === "weights"} onClose={() => setDialog(null)} title="Weights"><Weights course={course.id} value={g.categories} onDone={() => setDialog(null)} /></Drawer>
        </>
      )}
    </Load>
  );
}

function Weights({ course, value, onDone }: { course: string; value: Row[]; onDone: () => void }) {
  const [rows, setRows] = useState<Row[]>(value.map((c) => ({ id: c.id, name: c.name, weight: String(c.weight), drop_lowest: String(c.drop_lowest) })));
  const total = rows.reduce((sum, r) => sum + (Number(r.weight) || 0), 0);
  const save = useAction(() => api.put(`/courses/${course}/gradebook/categories`, { categories: rows.map((r) => ({ id: r.id ?? null, name: r.name, weight: Number(r.weight), drop_lowest: Number(r.drop_lowest) || 0 })) }), { done: "Weights saved", onDone });
  const set = (i: number, change: Row) => setRows(rows.map((r, n) => (n === i ? { ...r, ...change } : r)));
  return (
    <div className="space-y-3 px-5 pb-6">
      <div className="grid grid-cols-[minmax(0,1fr)_76px_88px_36px] items-end gap-2 text-xs text-soft"><span>Category</span><span>Weight %</span><span>Drop lowest</span><span /></div>
      {rows.map((r, i) => <div key={r.id ?? i} className="grid grid-cols-[minmax(0,1fr)_76px_88px_36px] gap-2"><Input aria-label="Name" value={r.name} onChange={(event) => set(i, { name: event.target.value })} /><Input aria-label="Weight" inputMode="decimal" className="text-right" value={r.weight} onChange={(event) => set(i, { weight: event.target.value })} /><Input aria-label="Drop lowest" inputMode="numeric" className="text-right" value={r.drop_lowest} onChange={(event) => set(i, { drop_lowest: event.target.value })} /><Button look="quiet" aria-label="Remove" className="btn-icon" icon={<X size={14} />} onClick={() => setRows(rows.filter((_, n) => n !== i))} /></div>)}
      <Button small look="quiet" icon={<Plus size={13} weight="bold" />} onClick={() => setRows([...rows, { name: "", weight: "0", drop_lowest: "0" }])}>Add a category</Button>
      <p className={cx("font-medium", total !== 100 && "text-bad")}>Adds up to {percent(total)}</p>
      <div className="flex justify-end gap-2"><Button onClick={onDone}>Cancel</Button><Button look="primary" disabled={total !== 100 || rows.some((r) => !r.name.trim())} busy={save.isPending} onClick={() => save.mutate()}>Save weights</Button></div>
    </div>
  );
}

// Discussions, shared with students -------------------------------------------------------------------------------------------

export function Discussions({ courseId }: { courseId: string }) {
  const [search, setSearch] = useSearchParams();
  const thread = search.get("thread");
  const { can } = useSession();
  const query = useApi<Row[]>(`/courses/${courseId}/discussions`);
  const [asking, setAsking] = useState(false);
  const open = (id: string | null) => setSearch((now) => { const next = new URLSearchParams(now); if (id) next.set("thread", id); else next.delete("thread"); return next; });
  const ask = useAction((v: Row) => api.post<Row>(`/courses/${courseId}/discussions`, v), { done: "Posted", onDone: (d) => { setAsking(false); open(d.id); }, quiet: true });
  if (thread) return <Conversation id={thread} onBack={() => open(null)} canModerate={can("lms.moderate")} />;
  return (
    <>
      <Toolbar><span className="ml-auto"><Button look="primary" onClick={() => setAsking(true)}>Ask or start a topic</Button></span></Toolbar>
      <Load query={query}>{(rows) => !rows.length ? <Empty title="No discussions yet" /> : <ul className="divide-y divide-rule">{rows.map((d) => <li key={d.id}><button type="button" onClick={() => open(d.id)} className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-canvas"><span className="min-w-0 flex-1"><span className="flex flex-wrap items-center gap-2 font-medium">{d.is_pinned && <PushPin aria-label="Pinned" size={15} weight="fill" />}{d.title}{d.kind === "doubt" && <Tag tone={d.status === "answered" ? "good" : "warn"}>{d.status === "answered" ? "Answered" : "Question"}</Tag>}{d.is_hidden && <Tag tone="bad">Hidden</Tag>}{d.status === "closed" && <Lock aria-label="Closed" size={14} />}</span><span className="line-clamp-1 text-soft">{d.body}</span><span className="text-xs text-soft">{d.author_name}, {ago(d.last_post_at)}</span></span><span className="flex-none text-soft">{plural(d.replies, "reply", "replies")}</span></button></li>)}</ul>}</Load>
      <Drawer open={asking} onClose={() => setAsking(false)} title="Start a topic"><Form fields={[{ name: "kind", label: "This is", kind: "choice", required: true, default: "doubt", choices: [["doubt", "A question"], ["discussion", "A discussion"]] }, { name: "title", label: "Title", required: true, max_length: 200 }, { name: "body", label: "Details", kind: "long_text", required: true, max_length: 5000 }]} submit="Post" onCancel={() => setAsking(false)} onSubmit={(v) => ask.mutateAsync(v)}><p className="text-soft">Everyone in this course can read it.</p></Form></Drawer>
    </>
  );
}

function Conversation({ id, onBack, canModerate }: { id: string; onBack: () => void; canModerate: boolean }) {
  const query = useApi(`/discussions/${id}`, undefined, { every: 20_000 });
  const [text, setText] = useState("");
  const reply = useAction(() => api.post(`/discussions/${id}/posts`, { body: text.trim() }), { done: "Reply posted", onDone: () => setText("") });
  const change = useAction((v: Row) => api.patch(`/discussions/${id}`, v), { done: "Saved" });
  const hide = useAction((v: Row) => api.patch(`/discussion-posts/${v.id}`, { is_hidden: v.is_hidden }), { done: "Saved" });
  return (
    <Load query={query}>
      {(d) => (
        <div>
          <div className="flex items-start justify-between gap-3 border-b border-rule px-4 py-3"><div><button type="button" onClick={onBack} className="mb-1 inline-flex items-center gap-1.5 text-xs font-medium text-soft hover:text-ink"><ArrowLeft aria-hidden size={13} weight="bold" /> All discussions</button><h3>{d.title}</h3></div>{canModerate && <Menu items={[{ label: d.is_pinned ? "Unpin" : "Pin to the top", onSelect: () => change.mutate({ is_pinned: !d.is_pinned }) }, { label: d.is_hidden ? "Show again" : "Hide from students", onSelect: () => change.mutate({ is_hidden: !d.is_hidden }) }, { label: d.status === "closed" ? "Reopen" : "Close", onSelect: () => change.mutate({ status: d.status === "closed" ? "open" : "closed" }) }]} />}</div>
          <ol className="divide-y divide-rule">{[d, ...d.posts].map((p: Row, i: number) => <li key={p.id} className={cx("flex items-start gap-3 px-4 py-3.5", p.is_hidden && "opacity-60")}><div className="min-w-0 flex-1"><p className="text-xs text-soft"><span className="font-medium text-ink">{p.author_name}</span>{p.author_is_staff && <Tag tone="good" icon={false}>Teacher</Tag>} {dateTime(p.created_at)}</p><p className="mt-1 max-w-[75ch] whitespace-pre-line">{p.body}</p></div>{canModerate && i > 0 && <Menu label="Moderate this reply" items={[{ label: p.is_hidden ? "Show again" : "Hide from students", onSelect: () => hide.mutate({ id: p.id, is_hidden: !p.is_hidden }) }]} />}</li>)}</ol>
          {d.status === "closed" ? <p className="border-t border-rule px-4 py-3 text-soft">This topic is closed.</p> : <form className="space-y-2 border-t border-rule px-4 py-3" onSubmit={(event) => { event.preventDefault(); if (text.trim()) reply.mutate(); }}><Textarea aria-label="Your reply" rows={3} placeholder="Write a reply" value={text} maxLength={5000} onChange={(event) => setText(event.target.value)} /><div className="flex justify-end"><Button type="submit" look="primary" disabled={!text.trim()} busy={reply.isPending}>Reply</Button></div></form>}
        </div>
      )}
    </Load>
  );
}

