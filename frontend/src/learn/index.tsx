import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { count, dateTime, dayMonth, longDate, percent, plural, today, words } from "../lib/format";
import { useMe } from "../lib/session";
import { Button, Empty, Figures, LinkButton, Load, Meter, Notice, Tag, TextLink, cx, useStoredUrl } from "../ui/basic";
import { FilePick, Textarea } from "../ui/form";
import { ArrowRight, CaretRight, Check, Lock, TextAlignLeft, X } from "../ui/icons";
import { Page, Sheet, Tabbed } from "../ui/page";
import { DataTable } from "../ui/table";
import { FileLinks } from "../staff/attachments";
import { CourseCard, Discussions, LESSON_ICON } from "../staff/courses";
import { Lessons } from "../staff/home";

/** What to do next, in order of date, then today's classes. */
export default function LearnHome() {
  const { user, student_id } = useMe();
  const home = useApi(`/family/${student_id}/home`, undefined, { every: 120_000 });
  const work = useApi<Row[]>("/learn/assignments");
  const courses = useApi<Row[]>("/learn/courses");
  const todo = work.data?.filter((a) => ["to_do", "returned", "missing"].includes(a.state) && a.can_submit) ?? [];
  return (
    <Load query={home} rows={7}>
      {(h) => (
        <Page title={`Hello, ${user.name.split(" ")[0]}`} intro={longDate(today())} aside={<>
          <Sheet title="Classes today" actions={<TextLink to="/learn/timetable" className="text-xs">Full week</TextLink>}>{h.lessons.length ? <Lessons rows={h.lessons} showSection={false} /> : <p className="px-4 pb-4 text-soft">No classes today.</p>}</Sheet>
          <Sheet title="Coming up"><Upcoming rows={h.upcoming.filter((u: Row) => u.kind !== "homework")} base="/learn" /></Sheet>
        </>}>
          <Sheet title={todo.length ? `${plural(todo.length, "thing")} to hand in` : "Nothing to hand in"}>
            {todo.length ? <ul className="divide-y divide-rule">{todo.slice(0, 6).map((a) => <li key={a.id}><Link to={`/learn/assignments/${a.id}`} className="flex items-center gap-3 px-4 py-3 no-underline hover:bg-canvas"><span className="min-w-0 flex-1"><span className="block text-base font-medium">{a.title}</span><span className="block text-soft">{a.subject}</span></span><DueTag work={a} /><CaretRight aria-hidden size={14} className="text-faint" /></Link></li>)}</ul> : <p className="px-4 pb-4 text-soft">You're up to date. New work appears here.</p>}
          </Sheet>
          <Sheet title="Carry on learning" actions={<TextLink to="/learn/courses" className="text-xs">All courses</TextLink>}>
            <Load query={courses} rows={3}>{(rows) => rows.length ? <ul className="divide-y divide-rule">{rows.slice(0, 5).map((c) => <li key={c.id}><Link to={`/learn/courses/${c.id}`} className="flex items-center gap-4 px-4 py-3 no-underline hover:bg-canvas"><span aria-hidden className="h-9 w-1.5 flex-none" style={{ background: c.color }} /><span className="min-w-0 flex-1"><span className="block truncate text-base font-medium">{c.title}</span><span className="block truncate text-soft">{c.teacher}</span></span><span className="w-24 flex-none sm:w-36"><Meter label={`Lessons done in ${c.title}`} value={c.progress.percent} /><span className="mt-1 block text-right text-xs text-soft">{c.progress.done} of {plural(c.progress.total, "lesson")}</span></span></Link></li>)}</ul> : <p className="px-4 pb-4 text-soft">Your teachers haven't published a course yet.</p>}</Load>
          </Sheet>
          <Sheet><Figures items={[{ label: "Attendance", value: percent(h.attendance?.percent), to: "/learn/attendance" }, ...(h.latest_result ? [{ label: h.latest_result.exam, value: percent(h.latest_result.percent), detail: `Grade ${h.latest_result.grade}`, to: "/learn/results" }] : [])]} /></Sheet>
        </Page>
      )}
    </Load>
  );
}

const PLACE: Record<string, string> = { exams: "exams", calendar: "calendar", assignments: "assignments" };

export function Upcoming({ rows, base }: { rows: Row[]; base: string }) {
  if (!rows.length) return <p className="px-4 pb-4 text-soft">Nothing in the next few weeks.</p>;
  return <ul className="px-4 pb-3">{rows.map((u) => <li key={u.title + u.on}><Link to={`${base}/${base === "/family" && u.link === "assignments" ? "homework" : (PLACE[u.link] ?? "calendar")}`} className="flex gap-3 py-1.5 no-underline hover:underline"><span className="w-14 flex-none text-soft tabular-nums">{dayMonth(u.on)}</span><span className="min-w-0">{u.title}<span className="text-soft">{u.kind === "holiday" || u.kind === "vacation" ? ", holiday" : u.kind === "homework" ? ", homework" : ""}</span></span></Link></li>)}</ul>;
}

export function DueTag({ work: a }: { work: Row }) {
  if (a.state === "missing") return <Tag tone="bad">Late</Tag>;
  if (a.state === "returned") return <Tag tone="warn">Do again</Tag>;
  if (a.state === "graded") return <Tag tone="good">{a.max_marks ? `${count(a.submission.marks)} / ${count(a.max_marks)}` : "Graded"}</Tag>;
  if (a.state === "handed_in") return <Tag tone="good">Handed in</Tag>;
  if (!a.due_at) return <Tag tone="note">No due date</Tag>;
  const hours = (new Date(a.due_at).getTime() - Date.now()) / 3_600_000;
  return <Tag tone={hours < 24 ? "bad" : hours < 72 ? "warn" : "note"}>{hours < 24 ? "Due today" : hours < 48 ? "Due tomorrow" : `Due ${dayMonth(a.due_at)}`}</Tag>;
}

export function LearnCourses() {
  const query = useApi<Row[]>("/learn/courses");
  return <Page title="Courses"><Load query={query}>{(rows) => rows.length ? <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">{rows.map((c) => <CourseCard key={c.id} course={c} to={`/learn/courses/${c.id}`}><Meter label={`Lessons done in ${c.title}`} value={c.progress.percent} /><span className="mt-1.5 block text-xs text-soft">{c.progress.done} of {plural(c.progress.total, "lesson")} done</span></CourseCard>)}</ul> : <Sheet><Empty title="No courses yet">They appear here when your teachers publish them.</Empty></Sheet>}</Load></Page>;
}

export function LearnCourse() {
  const { id = "" } = useParams();
  const query = useApi(`/learn/courses/${id}`);
  return (
    <Load query={query} rows={8}>
      {(c) => {
        const next = c.units.flatMap((u: Row) => u.lessons).find((l: Row) => l.state === "open");
        return (
          <Page title={c.title} back={{ to: "/learn/courses", label: "Courses" }} intro={c.teacher && `Taught by ${c.teacher}`} actions={next && <LinkButton look="primary" to={`/learn/lessons/${next.id}`}>{c.progress.done ? "Next lesson" : "Start"} <ArrowRight size={16} /></LinkButton>}>
            <div className="flex max-w-md items-center gap-3"><Meter label="Lessons done" value={c.progress.percent} /><span className="flex-none text-soft">{c.progress.done} of {c.progress.total} done</span></div>
            <Tabbed tabs={[
              { key: "lessons", label: "Lessons", content: () => (c.units.length ? <ol className="divide-y divide-line">{c.units.map((u: Row) => <li key={u.id} className="px-4 py-4"><h3 className="mb-1">{u.title}</h3><ul>{u.lessons.map((l: Row) => <LessonRow key={l.id} lesson={l} />)}</ul></li>)}</ol> : <Empty title="No lessons yet" />) },
              { key: "quizzes", label: "Tests", count: c.quizzes.length, content: () => (c.quizzes.length ? <ul className="divide-y divide-rule">{c.quizzes.map((q: Row) => <li key={q.id}><Link to={`/learn/quizzes/${q.id}`} className="flex items-center gap-3 px-4 py-3.5 no-underline hover:bg-canvas"><span className="min-w-0 flex-1"><span className="block text-base font-medium">{q.title}</span><span className="block text-soft">{plural(q.questions, "question")}{q.minutes && `, ${q.minutes} minutes`}{q.closes_at && `. Closes ${dateTime(q.closes_at)}`}</span></span>{q.running ? <Tag tone="warn">In progress</Tag> : q.final !== null ? <Tag tone="good">{count(q.final)} / {count(q.max_marks)}</Tag> : q.can_start ? <Tag tone="note">Open</Tag> : <Tag>{q.attempts.length ? "Done" : "Not open"}</Tag>}<CaretRight aria-hidden size={14} className="text-faint" /></Link></li>)}</ul> : <Empty title="No tests in this course yet" />) },
              { key: "discussions", label: "Discussions", content: () => <Discussions courseId={id} /> },
            ]} />
          </Page>
        );
      }}
    </Load>
  );
}

function LessonRow({ lesson: l }: { lesson: Row }) {
  const Icon = LESSON_ICON[l.kind] ?? TextAlignLeft;
  const locked = l.state === "locked";
  const face = (
    <>
      <span className={cx("flex size-8 flex-none items-center justify-center rounded-full", l.state === "done" ? "bg-good text-white" : locked ? "bg-panel text-faint" : "bg-brand-wash text-brand")}>{l.state === "done" ? <Check aria-hidden size={16} weight="bold" /> : locked ? <Lock aria-hidden size={15} /> : <Icon aria-hidden size={16} />}</span>
      <span className="min-w-0 flex-1"><span className={cx("block font-medium", locked && "text-soft")}>{l.title}</span><span className="block text-xs text-soft">{locked ? `Opens after “${l.prerequisite}”` : `${plural(l.minutes, "minute")}${l.state === "done" ? ", done" : ""}`}</span></span>
    </>
  );
  return <li className="border-b border-rule last:border-0">{locked ? <span className="flex items-center gap-3 py-2.5">{face}</span> : <Link to={`/learn/lessons/${l.id}`} className="flex items-center gap-3 py-2.5 no-underline hover:bg-canvas">{face}<CaretRight aria-hidden size={14} className="text-faint" /></Link>}</li>;
}

/** YouTube plays without its tracking cookies. Anything else opens in its own tab. */
const youtube = (url: string) => /(?:youtube\.com\/watch\?(?:.*&)?v=|youtu\.be\/|youtube\.com\/embed\/)([\w-]{11})/.exec(url)?.[1];

export function LessonPage() {
  const { id = "" } = useParams();
  const query = useApi(`/learn/lessons/${id}`);
  const course = useApi(query.data ? `/learn/courses/${query.data.course_id}` : null);
  const navigate = useNavigate();
  const { data: file } = useStoredUrl(query.data?.file_id);
  const all: Row[] = course.data?.units.flatMap((u: Row) => u.lessons) ?? [];
  const next = all[all.findIndex((l) => l.id === id) + 1];
  const done = useAction(() => api.post(`/learn/lessons/${id}/complete`), { done: "Lesson done", onDone: () => next && navigate(`/learn/lessons/${next.id}`) });
  return (
    <Load query={query} rows={8}>
      {(l) => {
        const video = l.kind === "video" && l.url ? youtube(l.url) : undefined;
        return (
          <Page title={l.title} back={{ to: `/learn/courses/${l.course_id}`, label: course.data?.title ?? "Course" }} intro={plural(l.minutes, "minute")}>
            <article className="hang max-w-3xl bg-paper px-4 py-5 sm:px-7">
              {video && <iframe title={l.title} src={`https://www.youtube-nocookie.com/embed/${video}`} allow="fullscreen; picture-in-picture" referrerPolicy="strict-origin-when-cross-origin" className="mb-5 aspect-video w-full rounded-md border-0 bg-ink" />}
              {l.kind === "video" && file && <video controls src={file} className="mb-5 aspect-video w-full rounded-md bg-ink"><track kind="captions" /></video>}
              {l.url && !video && <p className="mb-4"><a href={l.url} target="_blank" rel="noopener noreferrer" className="btn btn-plain">Open the link <ArrowRight size={16} /></a></p>}
              {l.file && l.kind !== "video" && file && (l.file.mime === "application/pdf" ? <iframe title={l.file.name} src={file} className="mb-5 h-[70dvh] w-full rounded-md border border-line" /> : l.file.mime.startsWith("image/") ? <img src={file} alt={l.title} className="mb-5 max-w-full rounded-md" /> : <p className="mb-4"><a href={file} target="_blank" rel="noopener noreferrer" className="btn btn-plain">Open {l.file.name}</a></p>)}
              {l.body && <div className="max-w-[65ch] space-y-4 text-lg leading-8 whitespace-pre-line">{l.body.split(/\n{2,}/).map((p: string, i: number) => <p key={i}>{p}</p>)}</div>}
              <FileLinks files={l.files} />
            </article>
            <div className="flex max-w-3xl flex-wrap items-center gap-3">{l.done ? <><Tag tone="good">Done</Tag>{next && next.state !== "locked" && <LinkButton look="primary" to={`/learn/lessons/${next.id}`}>Next: {next.title} <ArrowRight size={16} /></LinkButton>}</> : <Button look="primary" busy={done.isPending} onClick={() => done.mutate()}>{next ? "Done, next lesson" : "Mark as done"}</Button>}</div>
          </Page>
        );
      }}
    </Load>
  );
}

// Assignments ------------------------------------------------------------------------------------------------------------

export function LearnAssignments() {
  const query = useApi<Row[]>("/learn/assignments");
  const [search] = useSearchParams();
  const show = (rows: Row[], empty: string) => rows.length ? <ul className="divide-y divide-rule">{rows.map((a) => <li key={a.id}><Link to={`/learn/assignments/${a.id}`} className="flex items-center gap-3 px-4 py-3 no-underline hover:bg-canvas"><span className="min-w-0 flex-1"><span className="block text-base font-medium">{a.title}</span><span className="block text-soft">{a.subject}, {words(a.kind).toLowerCase()}</span></span><DueTag work={a} /><CaretRight aria-hidden size={14} className="text-faint" /></Link></li>)}</ul> : <Empty title={empty} />;
  const open = query.data?.filter((a) => ["to_do", "returned", "missing"].includes(a.state)) ?? [];
  const rest = query.data?.filter((a) => !open.includes(a)).reverse() ?? [];
  return <Page title="Homework and assignments" key={search.get("tab")}><Load query={query}>{() => <Tabbed tabs={[{ key: "open", label: "To do", count: open.length, content: () => show(open, "Nothing to do. Well done.") }, { key: "done", label: "Handed in", content: () => show(rest, "Nothing handed in yet") }]} />}</Load></Page>;
}

export function LearnAssignment() {
  const { id = "" } = useParams();
  const query = useApi<Row[]>("/learn/assignments");
  const a = query.data?.find((x) => x.id === id);
  if (query.data && !a) return <Page title="Assignment" back={{ to: "/learn/assignments", label: "Homework and assignments" }}><Sheet><Empty title="This work isn't available to you" /></Sheet></Page>;
  return <Load query={query}>{() => <Work key={(a as Row).submission?.id ?? "new"} work={a as Row} />}</Load>;
}

function Work({ work: a }: { work: Row }) {
  const own = a.submission;
  const editable = a.can_submit;
  const draftKey = `satrika-work:${a.id}`;
  const [text, setText] = useState<string>(() => localStorage.getItem(draftKey) ?? own?.body ?? "");
  const [files, setFiles] = useState<Row[]>(own?.files?.map((f: Row) => ({ id: f.file_id, name: f.name })) ?? []);
  const [again, setAgain] = useState(a.state !== "handed_in");
  const send = useAction((final: boolean) => api.post(`/learn/assignments/${a.id}/submit`, { body: text, file_ids: files.map((f) => f.id), final }), { done: (_, final) => (final ? "Handed in" : "Draft saved"), onDone: () => { localStorage.removeItem(draftKey); setAgain(false); } });
  const write = (value: string) => { setText(value); localStorage.setItem(draftKey, value); };
  return (
    <Page title={a.title} back={{ to: "/learn/assignments", label: "Homework and assignments" }} intro={<span className="flex flex-wrap items-center gap-3">{a.subject}, {a.teacher}{a.max_marks > 0 && <span>{count(a.max_marks)} marks</span>}<DueTag work={a} />{a.due_at && <span>Due {dateTime(a.due_at)}</span>}</span>}>
      <Sheet title="What to do" className="max-w-3xl"><div className="px-4 pb-5"><p className="max-w-[65ch] text-base whitespace-pre-line">{a.instructions || "No instructions were written. Ask your teacher if you aren't sure."}</p><FileLinks files={a.files} /></div></Sheet>
      {own && ["graded", "returned"].includes(a.state) && <Notice tone={a.state === "graded" ? "good" : "warn"} title={a.state === "graded" ? `${count(own.marks)} out of ${count(a.max_marks)}` : "Your teacher asked for changes"}>{own.feedback}{own.penalty > 0 && ` ${count(own.penalty)} taken off for being late.`}</Notice>}
      <Sheet title="Your work" className="max-w-3xl">
        {editable && again ? (
          <div className="space-y-4 px-4 pb-5">
            <Textarea aria-label="Your answer" rows={10} className="text-base" placeholder="Write here, or attach a photo or file below." value={text} maxLength={20_000} onChange={(event) => write(event.target.value)} />
            {files.length > 0 && <ul className="space-y-1.5">{files.map((f) => <li key={f.id} className="flex items-center justify-between gap-2 rounded-md bg-panel px-3 py-1.5"><span className="truncate">{f.name}</span><Button small look="quiet" aria-label={`Remove ${f.name}`} icon={<X size={14} />} onClick={() => setFiles(files.filter((x) => x.id !== f.id))} /></li>)}</ul>}
            <FilePick kind="submission" label="Add a photo or file" accept="image/*,.pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt" onUploaded={(f) => setFiles([...files, f])} />
            {a.state === "missing" && <Notice tone="warn">This is past its due date{a.late_penalty_percent ? `, so ${a.late_penalty_percent}% will be taken off` : ""}.</Notice>}
            <div className="flex flex-wrap gap-2"><Button look="primary" busy={send.isPending} disabled={!text.trim() && !files.length} onClick={() => send.mutate(true)}>Hand in</Button><Button busy={send.isPending} disabled={!text.trim() && !files.length} onClick={() => send.mutate(false)}>Save for later</Button></div>
          </div>
        ) : (
          <div className="px-4 pb-5">{own ? <><p className="mb-2 text-xs text-soft">Handed in {dateTime(own.submitted_at)}{own.is_late && ", late"}</p>{own.body && <p className="max-w-[65ch] whitespace-pre-line">{own.body}</p>}<FileLinks files={own.files} /></> : <p className="text-soft">{a.reason}</p>}{editable && !again && <Button className="mt-4" onClick={() => setAgain(true)}>Change and hand in again</Button>}</div>
        )}
      </Sheet>
    </Page>
  );
}

// Grades --------------------------------------------------------------------------------------------------------------------

export function LearnGrades() {
  const query = useApi<Row[]>("/learn/grades");
  return <Page title="Course grades" intro="Marks from assignments and tests in your courses. Examination results are separate."><Load query={query}>{(rows) => <CourseGrades rows={rows} />}</Load></Page>;
}

export function CourseGrades({ rows }: { rows: Row[] }) {
  const graded = rows.filter((r) => r.items.some((i: Row) => i.grade && i.grade.marks !== null));
  if (!graded.length) return <Sheet><Empty title="Nothing graded yet" /></Sheet>;
  return <>{graded.map((c) => <Sheet key={c.course_id} title={c.course} actions={c.total !== null && <span className="text-lg font-semibold">{percent(c.total)} {c.letter && <span className="text-soft">{c.letter}</span>}</span>}><DataTable label={c.course} rows={c.items} columns={[{ key: "title", label: "Work" }, { key: "category", label: "Counts under", minor: true, render: (i) => { const k = c.categories.find((x: Row) => x.id === i.category_id); return k ? `${k.name} (${percent(k.weight)})` : "–"; } }, { key: "grade", label: "Marks", num: true, render: (i) => (i.hidden ? <span className="text-soft">Not out yet</span> : i.grade?.is_excused ? "Excused" : i.grade?.marks === null || i.grade === null || i.grade === undefined ? "–" : `${count(i.grade.marks)} / ${count(i.max_marks)}`) }, { key: "feedback", label: "Feedback", minor: true, render: (i) => i.grade?.feedback || "–" }]} /></Sheet>)}</>;
}

