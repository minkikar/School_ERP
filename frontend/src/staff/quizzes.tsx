import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, dateTime, percent, plural } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Facts, Figures, IconButton, Load, Notice, Pager, Person, Status, Tag, cx } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Field, type FieldSpec, Form, Input, SearchBox, Select, Textarea } from "../ui/form";
import { Check, Plus, X } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { AnswerReview } from "../learn/answers";

export const QUESTION_KINDS: [string, string][] = [["single", "One right answer"], ["multiple", "Several right answers"], ["true_false", "True or false"], ["fill_blank", "Fill in the blank"], ["matching", "Match the pairs"], ["short", "Short answer"], ["long", "Long answer"]];
const kindName = (kind: string) => QUESTION_KINDS.find(([k]) => k === kind)?.[1] ?? kind;

const QUIZ: FieldSpec[] = [
  { name: "title", label: "Title", required: true, max_length: 200 }, { name: "kind", label: "Type", kind: "choice", required: true, default: "quiz", choices: [["quiz", "Quiz"], ["online_exam", "Online examination"]] }, { name: "minutes", label: "Time limit, minutes", kind: "integer", min: 1, max: 600, help: "Leave empty for no limit." },
  { name: "opens_at", label: "Opens", kind: "datetime" }, { name: "closes_at", label: "Closes", kind: "datetime" },
  { name: "attempts_allowed", label: "Attempts", kind: "integer", min: 1, max: 20, required: true, default: 1 }, { name: "scoring", label: "Which attempt counts", kind: "choice", required: true, default: "highest", choices: [["highest", "The best"], ["average", "The average"], ["first", "The first"], ["last", "The last"]] },
  { name: "pass_percent", label: "Pass mark, %", kind: "integer", min: 0, max: 100, required: true, default: 33 }, { name: "negative_percent", label: "Lost for a wrong choice, %", kind: "integer", min: 0, max: 100, required: true, default: 0, help: "25 takes away a quarter of the question's marks." },
  { name: "results", label: "Students see results", kind: "choice", required: true, default: "immediately", choices: [["immediately", "Straight away"], ["after_close", "After it closes"], ["when_released", "When I release them"]] }, { name: "draw_count", label: "Ask only some questions", kind: "integer", min: 1, help: "Each student gets this many, picked at random." },
  { name: "shuffle_questions", label: "Mix the order of questions", kind: "boolean" }, { name: "shuffle_options", label: "Mix the order of choices", kind: "boolean" }, { name: "instructions", label: "Instructions", kind: "long_text" },
];

export function QuizForm({ course, value, onDone }: { course: string; value?: Row; onDone: () => void }) {
  const navigate = useNavigate();
  const empty = { opens_at: null, closes_at: null, minutes: null, draw_count: null };
  const save = useAction((v: Row) => (value ? api.put<Row>(`/quizzes/${value.id}`, { ...empty, ...v }) : api.post<Row>(`/courses/${course}/quizzes`, v)), { done: value ? "Changes saved" : "Draft created. Now add questions.", onDone: (q) => { onDone(); if (!value) navigate(`/app/quizzes/${q.id}`); }, quiet: true });
  return <Form values={value} fields={QUIZ} submit={value ? "Save changes" : "Create draft"} onCancel={onDone} onSubmit={(v) => save.mutateAsync(v)} />;
}

export default function QuizPage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const navigate = useNavigate();
  const query = useApi(`/quizzes/${id}`);
  const [editing, setEditing] = useState(false);
  const confirm = useConfirm();
  const act = useAction((verb: string) => api.post(`/quizzes/${id}/${verb}`), { done: (_, verb) => ({ publish: "Published. Students have been told.", close: "Test closed", release: "Results released to students" })[verb as "publish"] });
  const remove = useAction(() => api.delete(`/quizzes/${id}`), { done: "Test deleted", onDone: () => navigate(`/app/courses/${query.data?.course_id}?tab=quizzes`) });
  const write = can("lms.author");
  return (
    <Load query={query} rows={8}>
      {(q) => {
        const total = q.questions.reduce((sum: number, x: Row) => sum + x.worth, 0);
        return (
          <Page title={q.title} back={{ to: `/app/courses/${q.course_id}?tab=quizzes`, label: q.course }} intro={<span className="flex flex-wrap items-center gap-3">{plural(q.questions.length, "question")}, {count(total)} marks{q.minutes && <span>{q.minutes} minutes</span>}<Status value={q.status} /></span>}
            actions={write && <>
              {q.status === "draft" && q.questions.length > 0 && <Button look="primary" onClick={async () => (await confirm({ title: "Publish this test?", body: "Students are told. Once somebody starts, the questions can't be changed.", action: "Publish" })) && act.mutate("publish")}>Publish</Button>}
              {q.results === "when_released" && !q.results_released && q.status !== "draft" && <Button look="primary" onClick={() => act.mutate("release")}>Release results</Button>}
              <Menu trigger={(show) => <Button onClick={show}>More</Button>} items={[{ label: "Edit settings", onSelect: () => setEditing(true) }, q.status === "published" && { label: "Close now", onSelect: async () => (await confirm({ title: "Close this test now?", body: "Attempts in progress are submitted as they are.", action: "Close test" })) && act.mutate("close") }, !q.locked && { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${q.title}?`, action: "Delete", danger: true })) && remove.mutate() }]} />
            </>}>
            {q.locked && <Notice>Students have started this test, so its questions are fixed.</Notice>}
            <Tabbed tabs={[
              { key: "questions", label: "Questions", content: () => <QuizQuestions quiz={q} canWrite={write && !q.locked} /> },
              { key: "results", label: "Results", hidden: q.status === "draft", content: () => <Results quiz={id} canGrade={can("lms.grade")} /> },
              { key: "settings", label: "Settings", content: () => <Facts columns={3} items={[["Opens", q.opens_at ? dateTime(q.opens_at) : "As soon as it is published"], ["Closes", q.closes_at ? dateTime(q.closes_at) : "Stays open"], ["Time limit", q.minutes ? `${q.minutes} minutes` : "None"], ["Attempts", count(q.attempts_allowed)], ["Pass mark", percent(q.pass_percent)], ["Lost for a wrong choice", percent(q.negative_percent)], ["Results shown", ({ immediately: "Straight away", after_close: "After it closes", when_released: "When released" })[q.results as "immediately"]], ["Questions for each student", q.draw_count ? `${q.draw_count}, picked at random` : "All of them"], ["Instructions", q.instructions]]} /> },
            ]} />
            <Drawer open={editing} onClose={() => setEditing(false)} title="Test settings"><QuizForm course={q.course_id} value={q} onDone={() => setEditing(false)} /></Drawer>
          </Page>
        );
      }}
    </Load>
  );
}

function QuizQuestions({ quiz, canWrite }: { quiz: Row; canWrite: boolean }) {
  const [adding, setAdding] = useState(false);
  const save = useAction((rows: { question_id: string; marks?: number | null }[]) => api.put(`/quizzes/${quiz.id}/questions`, { questions: rows }), { done: "Questions saved", onDone: () => setAdding(false) });
  const current = quiz.questions.map((q: Row) => ({ question_id: q.id, marks: q.worth }));
  return (
    <>
      {canWrite && <Toolbar><span className="ml-auto"><Button look="primary" icon={<Plus size={14} weight="bold" />} onClick={() => setAdding(true)}>Add questions</Button></span></Toolbar>}
      {!quiz.questions.length ? <Empty title="No questions yet" action={canWrite && <Button look="primary" onClick={() => setAdding(true)}>Choose from a question bank</Button>} /> : <ol className="divide-y divide-rule">{quiz.questions.map((q: Row, i: number) => <li key={q.id} className="flex items-start gap-3 px-4 py-3"><span className="w-7 flex-none text-right font-semibold tabular-nums">{i + 1}.</span><div className="min-w-0 flex-1"><QuestionFace question={q} /></div><span className="flex-none text-soft">{plural(q.worth, "mark")}</span>{canWrite && <IconButton small label={`Remove question ${i + 1}`} icon={<X size={15} />} onClick={() => save.mutate(current.filter((c: Row) => c.question_id !== q.id))} />}</li>)}</ol>}
      <Drawer wide open={adding} onClose={() => setAdding(false)} title="Add questions">{adding && <PickQuestions quiz={quiz} busy={save.isPending} onAdd={(ids) => save.mutate([...current, ...ids.map((question_id) => ({ question_id }))])} />}</Drawer>
    </>
  );
}

/** A question with its right answer marked, for teachers only. */
export function QuestionFace({ question: q }: { question: Row }) {
  return (
    <div>
      <p className="font-medium whitespace-pre-line">{q.prompt}</p>
      <p className="mb-1 text-xs text-soft">{[kindName(q.kind), q.difficulty, q.topic].filter(Boolean).join(", ")}</p>
      {q.options.choices && <ul>{q.options.choices.map((c: Row) => { const right = q.answer.correct.includes(c.id); return <li key={c.id} className={cx("flex items-center gap-2", right ? "font-medium text-good" : "text-soft")}>{right ? <Check aria-label="Right answer" size={15} weight="bold" /> : <span aria-hidden className="w-[15px] text-center">·</span>}{c.text}</li>; })}</ul>}
      {q.kind === "true_false" && <p className="font-medium text-good">{q.answer.value ? "True" : "False"}</p>}
      {q.kind === "fill_blank" && <p className="text-good">{q.answer.accepted.map((a: string[]) => a.join(" or ")).join("; ")}</p>}
      {q.kind === "short" && q.answer.accepted?.length > 0 && <p className="text-good">{q.answer.accepted.join(" or ")}</p>}
      {q.kind === "matching" && <ul className="text-soft">{q.options.left.map((l: Row) => <li key={l.id}>{l.text} → {q.options.right.find((r: Row) => r.id === q.answer.pairs[l.id])?.text}</li>)}</ul>}
      {q.kind === "long" && q.answer.model && <p className="text-soft">Model answer: {q.answer.model}</p>}
    </div>
  );
}

function PickQuestions({ quiz, onAdd, busy }: { quiz: Row; onAdd: (ids: string[]) => void; busy: boolean }) {
  const banks = useApi<Row[]>("/question-banks");
  const [bank, setBank] = useState("");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [random, setRandom] = useState(false);
  const chosen = bank || banks.data?.[0]?.id;
  const list = useApi<Paged>(chosen ? `/question-banks/${chosen}/questions` : null, { q, page_size: 100 }, { keep: true });
  const have = new Set(quiz.questions.map((x: Row) => x.id));
  const pick = useAction((v: Row) => api.post<{ question_ids: string[] }>(`/quizzes/${quiz.id}/pick`, { ...v, bank_id: chosen, exclude: [...have, ...picked] }), { onDone: (r) => { setPicked([...picked, ...r.question_ids]); setRandom(false); }, quiet: true });
  if (banks.data && !banks.data.length) return <Empty title="No question banks yet">Create one under “Question banks” first.</Empty>;
  return (
    <div className="pb-20">
      <div className="flex flex-wrap items-center gap-2 px-5 pb-3"><Select aria-label="Question bank" className="!w-auto max-w-72" choices={banks.data?.map((b) => [b.id, `${b.name} (${b.questions})`]) ?? []} value={chosen ?? ""} onChange={(event) => setBank(event.target.value)} /><SearchBox className="min-w-40 flex-1" label="Search questions" value={q} onChange={setQ} /><Button onClick={() => setRandom(true)}>Pick at random</Button></div>
      <Load query={list}>{(d) => <ul className="divide-y divide-rule border-t border-rule">{d.items.map((x: Row) => <li key={x.id}><label className={cx("flex items-start gap-3 px-5 py-3", have.has(x.id) ? "opacity-55" : "hover:bg-canvas")}><input type="checkbox" className="tick mt-1" disabled={have.has(x.id)} checked={have.has(x.id) || picked.includes(x.id)} onChange={(event) => setPicked(event.target.checked ? [...picked, x.id] : picked.filter((i) => i !== x.id))} /><span className="min-w-0 flex-1"><QuestionFace question={x} /></span><span className="flex-none text-soft">{plural(x.marks, "mark")}</span></label></li>)}</ul>}</Load>
      <div className="fixed right-0 bottom-0 flex w-full items-center justify-between gap-2 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><span>{plural(picked.length, "question")} chosen</span><Button look="primary" disabled={!picked.length} busy={busy} onClick={() => onAdd(picked)}>Add to the test</Button></div>
      <Modal open={random} onClose={() => setRandom(false)} title="Pick at random"><Form fields={[{ name: "count", label: "How many", kind: "integer", min: 1, max: 100, required: true, default: 5 }, { name: "difficulty", label: "Difficulty", kind: "choice", choices: ["easy", "medium", "hard"] }]} submit="Pick" onCancel={() => setRandom(false)} onSubmit={(v) => pick.mutateAsync(v)} /></Modal>
    </div>
  );
}

function Results({ quiz, canGrade }: { quiz: string; canGrade: boolean }) {
  const query = useApi(`/quizzes/${quiz}/results`);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Load query={query}>
      {(d) => (
        <>
          <Figures items={[{ label: "Taken by", value: `${d.taken} of ${d.students.length}` }, { label: "Average", value: d.average === null ? "–" : `${count(d.average)} / ${count(d.quiz.max_marks)}` }, { label: "Passed", value: count(d.passed) }, { label: "Waiting to be graded", value: count(d.waiting) }]} />
          <DataTable label="Results" rows={d.students} columns={[
            { key: "name", label: "Student", render: (s) => <Person name={s.name} detail={`Roll no. ${s.roll_no ?? "–"}`} /> }, { key: "final", label: "Marks", num: true, render: (s) => (s.final === null ? "–" : <span className="font-semibold">{count(s.final)} / {count(d.quiz.max_marks)}</span>) },
            { key: "attempts", label: "Attempts", render: (s) => <span className="flex flex-wrap gap-1.5">{s.attempts.map((a: Row) => <Button key={a.id} small look={a.status === "submitted" ? "primary" : "plain"} disabled={a.status === "in_progress"} onClick={() => setOpen(a.id)}>{a.status === "in_progress" ? "In progress" : a.status === "submitted" ? "Grade" : `No. ${a.number}: ${count(a.score)}`}</Button>)}{!s.attempts.length && <span className="text-soft">Not taken</span>}</span> },
          ]} />
          <h3 className="px-4 pt-5 pb-1">How each question went</h3>
          <DataTable label="Questions" rows={d.questions} columns={[{ key: "prompt", label: "Question", render: (q) => <span className="line-clamp-2 max-w-[60ch]">{q.prompt}</span> }, { key: "difficulty", label: "Set as", minor: true }, { key: "answered", label: "Answers", num: true }, { key: "average_percent", label: "Average", num: true, render: (q) => <span>{percent(q.average_percent)} {q.average_percent !== null && q.average_percent < 40 && <Tag tone="warn">Hard</Tag>}</span> }]} />
          <Drawer wide open={open !== null} onClose={() => setOpen(null)} title="Attempt">{open && <GradeAttempt id={open} canGrade={canGrade} onDone={() => setOpen(null)} />}</Drawer>
        </>
      )}
    </Load>
  );
}

function GradeAttempt({ id, canGrade, onDone }: { id: string; canGrade: boolean; onDone: () => void }) {
  const query = useApi(`/quiz-attempts/${id}`);
  const [marks, setMarks] = useState<Record<string, { marks: string; feedback: string }>>({});
  const save = useAction(() => api.post(`/quiz-attempts/${id}/grade`, { rows: Object.entries(marks).filter(([, v]) => v.marks !== "").map(([question_id, v]) => ({ question_id, marks: Number(v.marks), feedback: v.feedback })) }), { done: "Marks saved", onDone });
  return (
    <Load query={query}>
      {(a) => (
        <div className="pb-20">
          <p className="px-5 pb-3 text-soft">Handed in {dateTime(a.submitted_at)}{a.auto_submitted && ", when time ran out"}. {a.score !== null && <strong className="text-ink">{count(a.score)} of {count(a.max_marks)}</strong>}</p>
          <ol className="divide-y divide-rule border-t border-rule">{a.questions.map((q: Row, i: number) => (
            <li key={q.id} className="px-5 py-4"><AnswerReview question={q} number={i + 1} staff />
              {canGrade && (q.kind === "long" || q.kind === "short") && <div className="mt-3 grid gap-3 rounded-md bg-panel p-3 sm:grid-cols-[110px_minmax(0,1fr)]"><Field label={`Marks / ${count(q.worth)}`}>{(ids) => <Input {...ids} inputMode="decimal" value={marks[q.id]?.marks ?? (q.marks === null ? "" : String(q.marks))} onChange={(event) => setMarks({ ...marks, [q.id]: { feedback: marks[q.id]?.feedback ?? q.feedback, marks: event.target.value } })} />}</Field><Field label="Feedback" required={false}>{(ids) => <Input {...ids} value={marks[q.id]?.feedback ?? q.feedback} onChange={(event) => setMarks({ ...marks, [q.id]: { marks: marks[q.id]?.marks ?? String(q.marks ?? ""), feedback: event.target.value } })} />}</Field></div>}
            </li>
          ))}</ol>
          {canGrade && <div className="fixed right-0 bottom-0 flex w-full justify-end gap-2 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><Button onClick={onDone}>Close</Button><Button look="primary" disabled={!Object.keys(marks).length} busy={save.isPending} onClick={() => save.mutate()}>Save marks</Button></div>}
        </div>
      )}
    </Load>
  );
}

// Question banks -----------------------------------------------------------------------------------------------------------

export function QuestionBanks() {
  const { can } = useSession();
  const query = useApi<Row[]>("/question-banks");
  const [adding, setAdding] = useState(false);
  const add = useAction((v: Row) => api.post("/question-banks", v), { done: "Question bank created", onDone: () => setAdding(false), quiet: true });
  return (
    <Page title="Question banks" intro="Write a question once and use it in any test." actions={can("lms.author") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setAdding(true)}>New bank</Button>}>
      <Sheet><DataTable label="Question banks" rows={query.data} error={query.error} to={(b) => `/app/question-banks/${b.id}`} columns={[{ key: "name", label: "Bank", render: (b) => <span className="font-medium">{b.name}</span> }, { key: "subject", label: "Subject" }, { key: "class", label: "Class" }, { key: "questions", label: "Questions", num: true }]} empty={<Empty title="No question banks yet" />} /></Sheet>
      <Drawer open={adding} onClose={() => setAdding(false)} title="New question bank"><Form fields={[{ name: "name", label: "Name", required: true, placeholder: "Class 10 Science: electricity" }, { name: "subject_id", label: "Subject", kind: "reference", reference: "subjects" }, { name: "class_id", label: "Class", kind: "reference", reference: "classes" }, { name: "description", label: "Description", kind: "long_text", max_length: 500 }]} submit="Create bank" onCancel={() => setAdding(false)} onSubmit={(v) => add.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

export function QuestionBank() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const [filters, set] = useFilters({ q: "", kind: "", difficulty: "", page: "1" });
  const bank = useApi<Row[]>("/question-banks").data?.find((b) => b.id === id);
  const query = useApi<Paged>(`/question-banks/${id}/questions`, filters, { keep: true });
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const confirm = useConfirm();
  const remove = useAction((question: string) => api.delete(`/questions/${question}`), { done: "Question deleted" });
  const write = can("lms.author");
  return (
    <Page title={bank?.name ?? "Question bank"} back={{ to: "/app/question-banks", label: "Question banks" }} actions={write && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setEditing("new")}>Write a question</Button>}>
      <Sheet>
        <Toolbar><SearchBox className="min-w-44 flex-1 sm:max-w-xs" label="Search questions or topics" value={filters.q} onChange={(q) => set({ q })} /><Select aria-label="Kind" className="!w-auto" empty="Every kind" choices={QUESTION_KINDS} value={filters.kind} onChange={(event) => set({ kind: event.target.value })} /><Select aria-label="Difficulty" className="!w-auto" empty="Any difficulty" choices={["easy", "medium", "hard"]} value={filters.difficulty} onChange={(event) => set({ difficulty: event.target.value })} /></Toolbar>
        <Load query={query}>{(d) => !d.items.length ? <Empty title={filters.q || filters.kind || filters.difficulty ? "No question matches" : "No questions yet"} /> : <><ul className="divide-y divide-rule">{d.items.map((q) => <li key={q.id} className="flex items-start gap-4 px-4 py-3.5"><div className="min-w-0 flex-1"><QuestionFace question={q} /></div><span className="flex-none text-soft">{plural(q.marks, "mark")}</span>{write && <Menu label="Actions" items={[{ label: "Edit", onSelect: () => setEditing(q) }, { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: "Delete this question?", body: "Tests that already use it keep their copy.", action: "Delete", danger: true })) && remove.mutate(q.id) }]} />}</li>)}</ul><Pager page={d.page} pages={d.pages} total={d.total} onPage={(page) => set({ page: String(page) })} noun="question" /></>}</Load>
      </Sheet>
      <Drawer wide open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "Write a question" : "Edit question"}>{editing && <QuestionEditor bank={id} value={editing === "new" ? null : editing} onDone={() => setEditing(null)} />}</Drawer>
    </Page>
  );
}

const LETTERS = "abcdefghij";

function QuestionEditor({ bank, value, onDone }: { bank: string; value: Row | null; onDone: () => void }) {
  const [kind, setKind] = useState<string>(value?.kind ?? "single");
  const [prompt, setPrompt] = useState<string>(value?.prompt ?? "");
  const [choices, setChoices] = useState<{ id: string; text: string }[]>(value?.options.choices ?? ["a", "b", "c", "d"].map((id) => ({ id, text: "" })));
  const [correct, setCorrect] = useState<string[]>(value?.answer.correct ?? []);
  const [truth, setTruth] = useState<boolean>(value?.answer.value ?? true);
  const [blanks, setBlanks] = useState<string[]>(value?.kind === "fill_blank" ? value.answer.accepted.map((a: string[]) => a.join(", ")) : [""]);
  const [accepted, setAccepted] = useState<string>(value?.kind === "short" ? (value.answer.accepted ?? []).join(", ") : "");
  const [model, setModel] = useState<string>(value?.answer.model ?? "");
  const [pairs, setPairs] = useState<{ left: string; right: string }[]>(value?.kind === "matching" ? value.options.left.map((l: Row) => ({ left: l.text, right: value.options.right.find((r: Row) => r.id === value.answer.pairs[l.id])?.text ?? "" })) : [{ left: "", right: "" }, { left: "", right: "" }]);
  const [marks, setMarks] = useState(String(value?.marks ?? 1));
  const [difficulty, setDifficulty] = useState<string>(value?.difficulty ?? "medium");
  const [topic, setTopic] = useState<string>(value?.topic ?? "");
  const [explanation, setExplanation] = useState<string>(value?.explanation ?? "");
  const [problem, setProblem] = useState("");
  const list = (text: string) => text.split(",").map((t) => t.trim()).filter(Boolean);
  const save = useAction(() => {
    const real = choices.filter((c) => c.text.trim());
    const [options, answer]: [Row, Row] = {
      single: [{ choices: real }, { correct }], multiple: [{ choices: real }, { correct }], true_false: [{}, { value: truth }], fill_blank: [{}, { accepted: blanks.map(list) }],
      matching: [{ pairs }, {}], short: [{}, { accepted: list(accepted) }], long: [{}, { model }],
    }[kind] as [Row, Row];
    const body = { kind, prompt, options, answer, marks: Number(marks), difficulty, topic, explanation };
    return value ? api.put(`/questions/${value.id}`, body) : api.post(`/question-banks/${bank}/questions`, body);
  }, { done: "Question saved", onDone, quiet: true });
  const submit = () => { setProblem(""); save.mutateAsync().catch((e) => setProblem(Object.values(e.fields ?? {})[0] as string ?? e.message)); };
  return (
    <div className="space-y-5 px-5 pb-24">
      <Field label="Kind">{(ids) => <Select {...ids} className="sm:!w-64" choices={QUESTION_KINDS} value={kind} onChange={(event) => { setKind(event.target.value); setCorrect([]); }} />}</Field>
      <Field label="Question" help={kind === "fill_blank" ? "Type ____ where each blank goes." : undefined}>{(ids) => <Textarea {...ids} rows={3} value={prompt} onChange={(event) => setPrompt(event.target.value)} />}</Field>
      {(kind === "single" || kind === "multiple") && <fieldset><legend className="mb-1 font-medium">Choices</legend><p className="mb-2 text-xs text-soft">Tick the right {kind === "single" ? "one" : "ones"}.</p><ul className="space-y-2">{choices.map((c, i) => <li key={c.id} className="flex items-center gap-2"><input type={kind === "single" ? "radio" : "checkbox"} name="correct" className="size-4.5 accent-(--color-brand)" aria-label={`Choice ${i + 1} is right`} checked={correct.includes(c.id)} onChange={(event) => setCorrect(kind === "single" ? [c.id] : event.target.checked ? [...correct, c.id] : correct.filter((x) => x !== c.id))} /><Input aria-label={`Choice ${i + 1}`} value={c.text} onChange={(event) => setChoices(choices.map((x) => (x.id === c.id ? { ...x, text: event.target.value } : x)))} />{choices.length > 2 && <IconButton label={`Remove choice ${i + 1}`} icon={<X size={14} />} onClick={() => { setChoices(choices.filter((x) => x.id !== c.id)); setCorrect(correct.filter((x) => x !== c.id)); }} />}</li>)}</ul>{choices.length < 8 && <Button small look="quiet" className="mt-1" icon={<Plus size={13} weight="bold" />} onClick={() => setChoices([...choices, { id: [...LETTERS].find((l) => !choices.some((c) => c.id === l)) as string, text: "" }])}>Add a choice</Button>}</fieldset>}
      {kind === "true_false" && <fieldset><legend className="mb-1 font-medium">The statement is</legend><div className="flex gap-5">{[true, false].map((v) => <label key={String(v)} className="flex items-center gap-2"><input type="radio" name="truth" className="size-4.5 accent-(--color-brand)" checked={truth === v} onChange={() => setTruth(v)} />{v ? "True" : "False"}</label>)}</div></fieldset>}
      {kind === "fill_blank" && <fieldset><legend className="mb-1 font-medium">Accepted answers</legend><p className="mb-2 text-xs text-soft">One line for each blank. Separate different spellings with commas.</p>{blanks.map((b, i) => <div key={i} className="mb-2 flex gap-2"><Input aria-label={`Blank ${i + 1}`} value={b} onChange={(event) => setBlanks(blanks.map((x, n) => (n === i ? event.target.value : x)))} />{blanks.length > 1 && <IconButton label="Remove blank" icon={<X size={14} />} onClick={() => setBlanks(blanks.filter((_, n) => n !== i))} />}</div>)}<Button small look="quiet" icon={<Plus size={13} weight="bold" />} onClick={() => setBlanks([...blanks, ""])}>Another blank</Button></fieldset>}
      {kind === "matching" && <fieldset><legend className="mb-1 font-medium">Pairs</legend>{pairs.map((p, i) => <div key={i} className="mb-2 flex items-center gap-2"><Input aria-label={`Left ${i + 1}`} value={p.left} onChange={(event) => setPairs(pairs.map((x, n) => (n === i ? { ...x, left: event.target.value } : x)))} /><span aria-hidden>→</span><Input aria-label={`Right ${i + 1}`} value={p.right} onChange={(event) => setPairs(pairs.map((x, n) => (n === i ? { ...x, right: event.target.value } : x)))} />{pairs.length > 2 && <IconButton label="Remove pair" icon={<X size={14} />} onClick={() => setPairs(pairs.filter((_, n) => n !== i))} />}</div>)}<Button small look="quiet" icon={<Plus size={13} weight="bold" />} onClick={() => setPairs([...pairs, { left: "", right: "" }])}>Another pair</Button></fieldset>}
      {kind === "short" && <Field label="Accepted answers" required={false} help="Separate with commas. Leave empty to grade by hand.">{(ids) => <Input {...ids} value={accepted} onChange={(event) => setAccepted(event.target.value)} />}</Field>}
      {kind === "long" && <Field label="Model answer" required={false} help="Shown to teachers while grading, and to students with their results.">{(ids) => <Textarea {...ids} value={model} onChange={(event) => setModel(event.target.value)} />}</Field>}
      <div className="grid gap-4 sm:grid-cols-3"><Field label="Marks">{(ids) => <Input {...ids} inputMode="decimal" value={marks} onChange={(event) => setMarks(event.target.value)} />}</Field><Field label="Difficulty">{(ids) => <Select {...ids} choices={["easy", "medium", "hard"]} value={difficulty} onChange={(event) => setDifficulty(event.target.value)} />}</Field><Field label="Topic" required={false}>{(ids) => <Input {...ids} value={topic} onChange={(event) => setTopic(event.target.value)} />}</Field></div>
      <Field label="Explanation" required={false} help="Shown with the results.">{(ids) => <Textarea {...ids} rows={2} value={explanation} onChange={(event) => setExplanation(event.target.value)} />}</Field>
      {problem && <p role="alert" className="rounded-md bg-bad-wash px-3 py-2 font-medium text-bad">{problem}</p>}
      <div className="fixed right-0 bottom-0 flex w-full justify-end gap-2 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><Button onClick={onDone}>Cancel</Button><Button look="primary" busy={save.isPending} disabled={!prompt.trim() || !(Number(marks) > 0)} onClick={submit}>Save question</Button></div>
    </div>
  );
}
