import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, dateTime, plural, words } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Facts, Load, Person, Status, Tag } from "../ui/basic";
import { Drawer, useConfirm } from "../ui/feedback";
import { type FieldSpec, Form, Select } from "../ui/form";
import { CaretLeft, CaretRight, Plus } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Attachments, FileLinks } from "./attachments";
import { useSections } from "./pickers";

export default function Assignments() {
  const [{ status }, set] = useFilters({ status: "" });
  const query = useApi<Row[]>("/assignments", { status });
  const { can } = useSession();
  const [adding, setAdding] = useState(false);
  return (
    <Page title="Homework and assignments" actions={can("lms.author") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setAdding(true)}>Set homework</Button>}>
      <Sheet>
        <Toolbar><Select aria-label="Status" className="!w-auto" empty="Every status" choices={["draft", "published", "closed"]} value={status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
        <DataTable label="Assignments" rows={query.data} error={query.error} to={(a) => `/app/assignments/${a.id}`} columns={[
          { key: "title", label: "Work", render: (a) => <span className="font-medium">{a.title}<span className="block text-xs font-normal text-soft">{words(a.kind)}. {a.course ?? a.sections.join(", ")}</span></span> }, { key: "due_at", label: "Due", render: (a) => dateTime(a.due_at) },
          { key: "handed_in", label: "Handed in", num: true, render: (a) => `${a.handed_in} of ${a.students}` }, { key: "to_grade", label: "To grade", num: true, render: (a) => (a.to_grade ? <Tag tone="warn" icon={false}>{a.to_grade}</Tag> : "0") }, { key: "status", label: "Status", render: (a) => <Status value={a.status} /> },
        ]} empty={<Empty title="No homework set yet" />} />
      </Sheet>
      <Drawer open={adding} onClose={() => setAdding(false)} title="Set homework"><AssignmentForm onDone={() => setAdding(false)} /></Drawer>
    </Page>
  );
}

export function AssignmentForm({ course, value, onDone }: { course?: string; value?: Row; onDone: () => void }) {
  const sections = useSections();
  const courses = useApi<Row[]>(course || value ? null : "/courses", { status: "published" });
  const navigate = useNavigate();
  const save = useAction((v: Row) => (value ? api.put<Row>(`/assignments/${value.id}`, v) : api.post<Row>("/assignments", v)), { done: value ? "Changes saved" : "Saved as a draft. Publish it when you're ready.", onDone: (a) => { onDone(); if (!value) navigate(`/app/assignments/${a.id}`); }, quiet: true });
  const inCourse = course ?? value?.course_id;
  const fields: FieldSpec[] = [
    { name: "title", label: "Title", required: true, max_length: 200 }, { name: "instructions", label: "Instructions", kind: "long_text" },
    { name: "kind", label: "Type", kind: "choice", required: true, default: course ? "assignment" : "homework", choices: ["homework", "assignment", "project"] },
    ...(inCourse ? [] : [{ name: "course_id", label: "Course", kind: "choice", choices: courses.data?.map((c) => [c.id, c.title]) ?? [], help: "Leave empty for homework outside a course." } as FieldSpec, { name: "subject_id", label: "Subject", kind: "reference", reference: "subjects", required: true, when: (v: Row) => !v.course_id } as FieldSpec, { name: "section_ids", label: "Sections", kind: "checks", choices: sections, required: true, when: (v: Row) => !v.course_id } as FieldSpec]),
    { name: "max_marks", label: "Marks", kind: "decimal", min: 0, max: 1000, required: true, default: 10 }, { name: "due_at", label: "Due", kind: "datetime", required: true },
    { name: "allow_late", label: "Accept late work", kind: "boolean", default: true }, { name: "allow_resubmission", label: "Let students hand in again", kind: "boolean", default: true },
    { name: "late_penalty_percent", label: "Taken off late work, %", kind: "integer", min: 0, max: 100, default: 0, required: true, when: (v) => v.allow_late },
  ];
  return <Form values={value} fields={fields} submit={value ? "Save changes" : "Save draft"} onCancel={onDone} onSubmit={(v) => save.mutateAsync({ course_id: inCourse ?? null, section_ids: value?.section_ids ?? [], subject_id: value?.subject_id ?? null, ...v })} />;
}

export function AssignmentPage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const navigate = useNavigate();
  const query = useApi(`/assignments/${id}/submissions`);
  const [editing, setEditing] = useState(false);
  const [at, setAt] = useState<number | null>(null);
  const confirm = useConfirm();
  const publish = useAction(() => api.post(`/assignments/${id}/publish`), { done: "Published. Students have been told." });
  const close = useAction(() => api.post(`/assignments/${id}/close`), { done: "Closed. No more work can be handed in." });
  const remove = useAction(() => api.delete(`/assignments/${id}`), { done: "Deleted", onDone: () => navigate("/app/assignments") });
  const write = can("lms.author");
  return (
    <Load query={query} rows={8}>
      {({ assignment: a, students }) => {
        const handed = students.filter((s: Row) => s.attempts.length);
        const latest = (s: Row) => s.attempts[0];
        return (
          <Page title={a.title} back={{ to: a.course_id ? `/app/courses/${a.course_id}?tab=assignments` : "/app/assignments", label: a.course_id ? "Course" : "Homework and assignments" }} intro={<span className="flex flex-wrap items-center gap-3">{words(a.kind)}, {count(a.max_marks)} marks<span>Due {dateTime(a.due_at)}</span><Status value={a.status} /></span>}
            actions={write && <>{a.status === "draft" && <Button look="primary" busy={publish.isPending} onClick={() => publish.mutate()}>Publish</Button>}<Menu trigger={(show) => <Button onClick={show}>More</Button>} items={[{ label: "Edit", onSelect: () => setEditing(true) }, a.status === "published" && { label: "Close", onSelect: () => close.mutate() }, !handed.length && { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${a.title}?`, action: "Delete", danger: true })) && remove.mutate() }]} /></>}>
            <Tabbed tabs={[
              { key: "work", label: "Work", count: handed.length, content: () => (
                <DataTable label="Submissions" rows={students} onRow={(s) => { const n = handed.indexOf(s); if (n >= 0) setAt(n); }} columns={[
                  { key: "name", label: "Student", render: (s) => <Person name={s.name} detail={s.section} /> }, { key: "submitted_at", label: "Handed in", render: (s) => (latest(s) ? <span>{dateTime(latest(s).submitted_at)}{latest(s).is_late && <span className="ml-2"><Tag tone="warn">Late</Tag></span>}</span> : <span className="text-soft">Not yet</span>) },
                  { key: "status", label: "Status", render: (s) => (latest(s) ? <Status value={latest(s).status} label={latest(s).status === "submitted" ? "To grade" : undefined} /> : "–") }, { key: "marks", label: "Marks", num: true, render: (s) => (latest(s)?.marks !== null && latest(s)?.marks !== undefined ? `${count(latest(s).marks)} / ${count(a.max_marks)}` : "–") },
                ]} empty={<Empty title="No students get this work" />} />
              ) },
              { key: "about", label: "Instructions", content: () => <div className="space-y-3 px-4 py-4"><p className="max-w-[75ch] whitespace-pre-line">{a.instructions || "No instructions."}</p><Facts items={[["Late work", a.allow_late ? (a.late_penalty_percent ? `Accepted, ${a.late_penalty_percent}% taken off` : "Accepted") : "Not accepted"], ["Handing in again", a.allow_resubmission ? "Allowed" : "Not allowed"]]} /><h3>Files</h3><div className="rounded-md border border-line"><Attachments entity="assignments" id={id} kind="learning" canWrite={write} empty="No files" /></div></div> },
            ]} />
            <Drawer open={editing} onClose={() => setEditing(false)} title="Edit"><AssignmentForm value={a} onDone={() => setEditing(false)} /></Drawer>
            <Drawer wide open={at !== null} onClose={() => setAt(null)} title={at !== null ? handed[at]?.name : ""}>{at !== null && handed[at] && <Grade key={latest(handed[at]).id} student={handed[at]} max={a.max_marks} canGrade={can("lms.grade")} position={`${at + 1} of ${handed.length}`} onMove={(by) => setAt(Math.min(handed.length - 1, Math.max(0, at + by)))} />}</Drawer>
          </Page>
        );
      }}
    </Load>
  );
}

function Grade({ student, max, canGrade, position, onMove }: { student: Row; max: number; canGrade: boolean; position: string; onMove: (by: number) => void }) {
  const work = student.attempts[0];
  const save = useAction((v: Row) => api.post(`/submissions/${work.id}/grade`, v), { done: (_, v) => (v.return_for_changes ? "Returned to the student" : "Graded. The student has been told."), onDone: () => onMove(1), quiet: true });
  return (
    <div>
      <div className="flex items-center justify-between gap-2 border-b border-rule px-5 pb-3"><Button small icon={<CaretLeft size={14} />} onClick={() => onMove(-1)}>Previous</Button><span className="text-soft">{position}</span><Button small onClick={() => onMove(1)}>Next <CaretRight size={14} /></Button></div>
      <div className="space-y-3 px-5 py-4">
        <p className="text-xs text-soft">Handed in {dateTime(work.submitted_at)}{student.attempts.length > 1 && `, ${plural(student.attempts.length, "attempt")}`} {work.is_late && <Tag tone="warn">Late</Tag>}</p>
        {work.body && <p className="max-w-[75ch] whitespace-pre-line">{work.body}</p>}
        <FileLinks files={work.files} />
        {!work.body && !work.files?.length && <p className="text-soft">Nothing was written or attached.</p>}
      </div>
      {canGrade && <div className="border-t border-line pt-4"><Form values={work} fields={[{ name: "marks", label: `Marks out of ${count(max)}`, kind: "decimal", min: 0, max }, { name: "return_for_changes", label: "Return for changes instead", kind: "boolean" }, { name: "feedback", label: "Feedback", kind: "long_text", max_length: 4000 }]} submit="Save and go on" onSubmit={(v) => save.mutateAsync({ marks: null, ...v })} /></div>}
    </div>
  );
}
