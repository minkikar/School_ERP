import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { ApiError, type Row, api } from "../lib/api";
import { useAction, useApi, useTitle } from "../lib/data";
import { count, dateTime, percent, plural } from "../lib/format";
import { Button, Empty, Facts, Failed, Figures, LinkButton, Load, Loading, Notice, Status, Tag, cx } from "../ui/basic";
import { useConfirm } from "../ui/feedback";
import { CaretLeft, CaretRight, Flag, Timer } from "../ui/icons";
import { Page, Sheet } from "../ui/page";
import { AnswerInput, AnswerReview, isAnswered } from "./answers";

export function QuizIntro() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const query = useApi(`/learn/quizzes/${id}`);
  const confirm = useConfirm();
  const start = useAction(() => api.post<Row>(`/learn/quizzes/${id}/start`), { onDone: (a) => navigate(`/learn/attempts/${a.attempt_id}`) });
  return (
    <Load query={query} rows={6}>
      {(q) => (
        <Page title={q.title} back={{ to: `/learn/courses/${q.course_id}`, label: q.course }}>
          <Sheet className="max-w-3xl">
            <Facts columns={3} items={[["Questions", count(q.questions)], ["Marks", count(q.max_marks)], ["Time", q.minutes ? `${q.minutes} minutes` : "No limit"], ["Opens", q.opens_at ? dateTime(q.opens_at) : "Open now"], ["Closes", q.closes_at ? dateTime(q.closes_at) : "Stays open"], ["Attempts left", `${q.attempts_left} of ${q.attempts_allowed}`]]} />
            {q.negative_percent > 0 && <div className="px-4 pb-3"><Notice tone="warn">A wrong choice takes away {percent(q.negative_percent)} of that question's marks. Leaving it empty costs nothing.</Notice></div>}
            {q.instructions && <p className="max-w-[70ch] px-4 pb-4 whitespace-pre-line">{q.instructions}</p>}
            <div className="border-t border-rule px-4 py-4">
              {q.running ? <LinkButton look="primary" to={`/learn/attempts/${q.running}`}>Go on with your attempt</LinkButton>
                : q.can_start ? <Button look="primary" busy={start.isPending} onClick={async () => (!q.minutes || (await confirm({ title: "Ready to begin?", body: `The clock starts now and runs for ${q.minutes} minutes, even if you close the page. Your answers are saved as you go.`, action: "Start" }))) && start.mutate()}>Start</Button>
                : <p className="text-soft">{q.reason}</p>}
            </div>
          </Sheet>
          {q.attempts.length > 0 && <Sheet title="Your attempts" className="max-w-3xl"><ul className="divide-y divide-rule">{q.attempts.map((a: Row) => <li key={a.id} className="flex items-center justify-between gap-3 px-4 py-3"><span>Attempt {a.number}<span className="block text-xs text-soft">{dateTime(a.submitted_at)}</span></span><span className="flex items-center gap-3">{a.score !== null ? <span className="font-semibold">{count(a.score)} / {count(q.max_marks)}</span> : <Status value={a.status} label={a.status === "submitted" ? "Being graded" : "Result not out yet"} />}<LinkButton small to={`/learn/attempts/${a.id}`}>See</LinkButton></span></li>)}</ul></Sheet>}
        </Page>
      )}
    </Load>
  );
}

export default function Attempt() {
  const { id = "" } = useParams();
  const [data, setData] = useState<Row | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(() => { setError(null); api.get(`/learn/attempts/${id}`).then(setData, setError); }, [id]);
  useEffect(load, [load]);
  if (error) return <Page title="Test"><Sheet><Failed error={error} retry={load} /></Sheet></Page>;
  if (!data) return <Loading />;
  return data.open ? <Player paper={data.paper} onFinish={load} /> : <Review result={data.result} />;
}

const clockFace = (seconds: number) => `${seconds >= 3600 ? `${Math.floor(seconds / 3600)}:` : ""}${String(Math.floor((seconds % 3600) / 60)).padStart(seconds >= 3600 ? 2 : 1, "0")}:${String(seconds % 60).padStart(2, "0")}`;

/** The clock and the marking belong to the server. This page saves each answer as it is given, retries when the
 *  connection drops, and submits when time runs out. */
function Player({ paper, onFinish }: { paper: Row; onFinish: () => void }) {
  useTitle(paper.title);
  const [at, setAt] = useState(0);
  const [answers, setAnswers] = useState<Record<string, Row>>(() => Object.fromEntries(paper.questions.map((q: Row) => [q.id, q.response ?? {}])));
  const [flags, setFlags] = useState<string[]>([]);
  const [left, setLeft] = useState<number | null>(paper.seconds_left);
  const [saving, setSaving] = useState<"saved" | "saving" | "offline">("saved");
  const [failure, setFailure] = useState("");
  const [sending, setSending] = useState(false);
  const waiting = useRef(new Map<string, Row>());
  const job = useRef<Promise<boolean> | null>(null);
  const submitting = useRef(false);
  const finished = useRef(false);
  const ends = useRef(paper.seconds_left === null ? null : performance.now() + paper.seconds_left * 1000);
  const confirm = useConfirm();
  const base = `/learn/attempts/${paper.attempt_id}`;

  const finish = useCallback(() => {
    finished.current = true;
    onFinish();
  }, [onFinish]);

  /** Sends every unsaved answer. Callers share one run, so awaiting it means everything typed so far is safe. */
  const flush = useCallback((): Promise<boolean> => {
    job.current ??= (async () => {
      while (waiting.current.size) {
        const [question, response] = waiting.current.entries().next().value as [string, Row];
        setSaving("saving");
        try {
          const saved = await api.put<Row>(`${base}/answers/${question}`, { response });
          // The server's clock wins over this device's.
          if (saved.seconds_left !== null) ends.current = performance.now() + saved.seconds_left * 1000;
          if (waiting.current.get(question) === response) waiting.current.delete(question);
        } catch (error) {
          if ((error as ApiError).status === 409) finish();
          else setSaving("offline");
          return false;
        }
      }
      setSaving("saved");
      return true;
    })().finally(() => (job.current = null));
    return job.current;
  }, [base, finish]);

  const submit = useCallback(
    async (timeUp = false) => {
      if (finished.current || submitting.current) return;
      submitting.current = true;
      setSending(true);
      setFailure("");
      const safe = await flush();
      try {
        if (finished.current) return;
        if (!safe && !timeUp) throw new ApiError(0, "offline", "Your last answers aren't saved yet. Check your connection, then try again.");
        await api.post(`${base}/submit`);
        finish();
      } catch (error) {
        if ((error as ApiError).status === 409) finish();
        else setFailure((error as ApiError).message);
      } finally {
        submitting.current = false;
        setSending(false);
      }
    },
    [base, flush, finish],
  );

  useEffect(() => {
    const timer = setInterval(() => {
      if (ends.current !== null) {
        const now = Math.max(0, Math.round((ends.current - performance.now()) / 1000));
        setLeft(now);
        if (now === 0) void submit(true);
      }
      if (waiting.current.size) void flush();
    }, 1000);
    const warn = (event: BeforeUnloadEvent) => { if (waiting.current.size) event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => { clearInterval(timer); window.removeEventListener("beforeunload", warn); };
  }, [flush, submit]);

  const questions: Row[] = paper.questions;
  const q = questions[at];
  const done = questions.filter((x) => isAnswered(answers[x.id])).length;
  const answer = (response: Row) => { setAnswers({ ...answers, [q.id]: response }); waiting.current.set(q.id, response); };
  const flagged = flags.includes(q.id);
  const low = left !== null && left <= 60;
  return (
    <div className="mx-auto max-w-4xl px-4 pt-4 pb-32 sm:px-7">
      <header className="sticky top-14 z-20 -mx-4 mb-5 flex items-center gap-4 border-b-2 border-ink bg-canvas px-4 py-2.5 sm:-mx-7 sm:px-7">
        <div className="min-w-0 flex-1"><h1 className="truncate !text-lg !leading-6">{paper.title}</h1><p aria-live="polite" className={cx("text-xs", saving === "offline" ? "font-medium text-bad" : "text-soft")}>{saving === "offline" ? "Not saved yet. Trying again. Keep this page open." : saving === "saving" ? "Saving…" : `${done} of ${questions.length} answered, all saved`}</p></div>
        {left !== null && <span role="timer" className={cx("flex items-center gap-1.5 rounded-md px-2.5 py-1 text-lg font-semibold tabular-nums", low ? "bg-bad text-white" : "bg-panel")}><Timer aria-hidden size={20} weight="bold" />{clockFace(left)}</span>}
        <span className="sr-only" aria-live="assertive">{left === 300 ? "Five minutes left" : left === 60 ? "One minute left" : ""}</span>
      </header>
      {failure && <div className="mb-4"><Notice tone="bad" title="Your test wasn't submitted" action={<Button small onClick={() => void submit()}>Try again</Button>}>{failure}</Notice></div>}
      <section aria-labelledby="question" className="hang bg-paper px-4 pt-4 pb-6 sm:px-6">
        <div className="mb-3 flex items-center justify-between gap-3 text-soft"><span>Question {at + 1} of {questions.length}</span><span>{plural(q.marks, "mark")}</span></div>
        <h2 id="question" className="mb-4 max-w-[65ch] !text-xl whitespace-pre-line">{q.prompt}</h2>
        <AnswerInput key={q.id} question={q} response={answers[q.id]} onChange={answer} disabled={sending} />
        <div className="mt-5 flex flex-wrap items-center gap-2"><Button small look="quiet" aria-pressed={flagged} icon={<Flag size={16} weight={flagged ? "fill" : "regular"} />} onClick={() => setFlags(flagged ? flags.filter((f) => f !== q.id) : [...flags, q.id])}>{flagged ? "Marked to check" : "Mark to check later"}</Button>{isAnswered(answers[q.id]) && <Button small look="quiet" onClick={() => answer({})}>Clear answer</Button>}</div>
      </section>
      <nav aria-label="Questions" className="mt-6"><ol className="flex flex-wrap gap-1.5">{questions.map((x, i) => { const ok = isAnswered(answers[x.id]); const marked = flags.includes(x.id); return <li key={x.id}><button type="button" aria-current={i === at || undefined} aria-label={`Question ${i + 1}, ${ok ? "answered" : "not answered"}${marked ? ", marked to check" : ""}`} onClick={() => setAt(i)} className={cx("relative flex size-10 items-center justify-center rounded-md border font-semibold tabular-nums", i === at ? "border-ink ring-2 ring-ink" : ok ? "border-brand" : "border-line", ok ? "bg-brand-wash text-brand" : "bg-paper")}>{i + 1}{marked && <Flag aria-hidden size={12} weight="fill" className="absolute top-0.5 right-0.5 text-warn" />}</button></li>; })}</ol></nav>
      <div className="fixed inset-x-0 bottom-0 z-40 border-t-2 border-ink bg-paper px-4 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] lg:left-64"><div className="mx-auto flex max-w-4xl items-center justify-between gap-2"><Button icon={<CaretLeft size={16} />} disabled={at === 0} onClick={() => setAt(at - 1)}>Back</Button>{at < questions.length - 1 ? <><Button look="quiet" className="max-sm:hidden" onClick={() => setAt(questions.length - 1)}>Go to the end</Button><Button look="primary" onClick={() => setAt(at + 1)}>Next <CaretRight size={16} /></Button></> : <Button look="primary" busy={sending} onClick={async () => { const empty = questions.length - done; if (await confirm({ title: "Hand in your test?", body: empty ? `${plural(empty, "question")} ${empty === 1 ? "has" : "have"} no answer.${flags.length ? ` ${flags.length} marked to check.` : ""} You can't change anything afterwards.` : `Every question is answered.${flags.length ? ` ${flags.length} marked to check.` : ""} You can't change anything afterwards.`, action: "Hand in" })) void submit(); }}>Hand in</Button>}</div></div>
    </div>
  );
}

function Review({ result: r }: { result: Row }) {
  return (
    <Page title={r.title} back={{ to: `/learn/quizzes/${r.quiz_id}`, label: "About this test" }} intro={r.auto_submitted ? "Handed in when time ran out." : `Handed in ${dateTime(r.submitted_at)}.`}>
      {!r.visible ? <Sheet className="max-w-3xl"><Empty title="Your answers are in">Your teacher will share the result later. You'll get a notification.</Empty></Sheet> : (
        <>
          <Sheet className="max-w-3xl">{r.score === null ? <div className="p-4"><Notice title="Your teacher is still grading this">Questions with written answers are read by a person.</Notice></div> : <Figures items={[{ label: "Marks", value: `${count(r.score)} / ${count(r.max_marks)}` }, { label: "Percent", value: percent(r.percent) }, { label: "Result", value: <Tag tone={r.percent >= r.pass_percent ? "good" : "bad"}>{r.percent >= r.pass_percent ? "Passed" : "Not passed"}</Tag> }]} />}{!r.answers_shown && <p className="border-t border-rule px-4 py-3 text-soft">The right answers appear once the test has closed for everyone.</p>}</Sheet>
          <Sheet title="Question by question" className="max-w-3xl"><ol className="divide-y divide-rule">{r.questions.map((q: Row, i: number) => <li key={q.id} className="px-4 py-4"><AnswerReview question={q} number={i + 1} /></li>)}</ol></Sheet>
        </>
      )}
    </Page>
  );
}

