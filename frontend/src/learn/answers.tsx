import type { Row } from "../lib/api";
import { count } from "../lib/format";
import { Tag, cx } from "../ui/basic";
import { Input, Select, Textarea } from "../ui/form";
import { Check, X } from "../ui/icons";

type InputProps = { question: Row; response: Row; onChange: (response: Row) => void; disabled?: boolean };

const choiceLook = (on: boolean) => cx("flex min-h-12 w-full cursor-pointer items-center gap-3 rounded-md border px-3.5 py-2.5 text-left text-base", on ? "border-brand bg-brand-wash font-medium" : "border-line hover:bg-canvas");

/** One question's answer controls. Every target is large enough for a thumb. */
export function AnswerInput({ question: q, response, onChange, disabled }: InputProps) {
  if (q.kind === "single" || q.kind === "multiple") {
    const many = q.kind === "multiple";
    const chosen: string[] = many ? (response.choices ?? []) : response.choice ? [response.choice] : [];
    return (
      <div role={many ? "group" : "radiogroup"} aria-label={many ? "Choose every right answer" : "Choose one answer"} className="space-y-2">
        {many && <p className="text-soft">Choose every right answer.</p>}
        {q.options.choices.map((c: Row) => (
          <label key={c.id} className={choiceLook(chosen.includes(c.id))}>
            <input type={many ? "checkbox" : "radio"} name={`q-${q.id}`} disabled={disabled} className="size-5 flex-none accent-(--color-brand)" checked={chosen.includes(c.id)} onChange={(event) => onChange(many ? { choices: event.target.checked ? [...chosen, c.id] : chosen.filter((x) => x !== c.id) } : { choice: c.id })} />
            <span className="min-w-0">{c.text}</span>
          </label>
        ))}
      </div>
    );
  }
  if (q.kind === "true_false") return (
    <div role="radiogroup" aria-label="True or false" className="grid grid-cols-2 gap-2">
      {[true, false].map((value) => <label key={String(value)} className={choiceLook(response.value === value)}><input type="radio" name={`q-${q.id}`} disabled={disabled} className="size-5 flex-none accent-(--color-brand)" checked={response.value === value} onChange={() => onChange({ value })} />{value ? "True" : "False"}</label>)}
    </div>
  );
  if (q.kind === "fill_blank") {
    const texts: string[] = Array.from({ length: q.options.blanks }, (_, i) => response.texts?.[i] ?? "");
    return <div className="space-y-2">{texts.map((text, i) => <Input key={i} disabled={disabled} aria-label={texts.length > 1 ? `Blank ${i + 1}` : "Your answer"} placeholder={texts.length > 1 ? `Blank ${i + 1}` : "Your answer"} className="!min-h-12 max-w-md text-base" value={text} autoComplete="off" onChange={(event) => onChange({ texts: texts.map((t, n) => (n === i ? event.target.value : t)) })} />)}</div>;
  }
  if (q.kind === "matching") {
    const pairs: Record<string, string> = response.pairs ?? {};
    return <ul className="space-y-2">{q.options.left.map((left: Row) => <li key={left.id} className="grid items-center gap-2 sm:grid-cols-2"><span className="font-medium">{left.text}</span><Select aria-label={`Match for ${left.text}`} disabled={disabled} className="!min-h-12 text-base" empty="Choose…" choices={q.options.right.map((r: Row) => [r.id, r.text])} value={pairs[left.id] ?? ""} onChange={(event) => { const next = { ...pairs }; if (event.target.value) next[left.id] = event.target.value; else delete next[left.id]; onChange({ pairs: next }); }} /></li>)}</ul>;
  }
  return q.kind === "short"
    ? <Input aria-label="Your answer" disabled={disabled} placeholder="Your answer" className="!min-h-12 max-w-xl text-base" maxLength={500} value={response.text ?? ""} autoComplete="off" onChange={(event) => onChange({ text: event.target.value })} />
    : <Textarea aria-label="Your answer" disabled={disabled} rows={9} maxLength={20_000} className="text-base" value={response.text ?? ""} onChange={(event) => onChange({ text: event.target.value })} />;
}

export function isAnswered(response: Row | undefined): boolean {
  if (!response) return false;
  return Object.values(response).some((v) => (Array.isArray(v) ? v.some((x) => String(x).trim()) : typeof v === "object" && v !== null ? Object.keys(v).length > 0 : typeof v === "boolean" || Boolean(String(v ?? "").trim())));
}

/** An answered question with its marks, and the right answer when the server has revealed it. */
export function AnswerReview({ question: q, number, staff }: { question: Row; number: number; staff?: boolean }) {
  const { response = {}, answer } = q;
  const chosen: string[] = q.kind === "single" ? [response.choice] : (response.choices ?? []);
  const who = staff ? "The student's answer" : "Your answer";
  const none = <span className="text-soft">No answer</span>;
  return (
    <div>
      <div className="flex items-start justify-between gap-3">
        <p className="text-base font-medium whitespace-pre-line"><span className="mr-1.5 tabular-nums">{number}.</span>{q.prompt}</p>
        <span className="flex-none">{q.marks === null ? <Tag tone="warn">To be graded</Tag> : <Tag tone={q.marks >= q.worth ? "good" : q.marks > 0 ? "warn" : "bad"}>{count(q.marks)} / {count(q.worth)}</Tag>}</span>
      </div>
      <div className="mt-2 space-y-1.5">
        {q.options?.choices?.map((c: Row) => {
          const picked = chosen.includes(c.id);
          const right = answer?.correct?.includes(c.id);
          return <p key={c.id} className={cx("flex items-center gap-2", right && "font-medium text-good", picked && !right && answer && "text-bad")}>{right ? <Check aria-hidden size={16} weight="bold" /> : picked && answer ? <X aria-hidden size={16} weight="bold" /> : <span aria-hidden className="w-4 text-center">{picked ? "•" : ""}</span>}{c.text}{picked && <span className="text-xs text-soft">({staff ? "chosen" : "your choice"})</span>}{right && !picked && <span className="text-xs text-soft">(right answer)</span>}</p>;
        })}
        {q.kind === "true_false" && <p>{who}: {typeof response.value === "boolean" ? (response.value ? "True" : "False") : none}{answer && <span className="text-good"> The right answer is {answer.value ? "true" : "false"}.</span>}</p>}
        {q.kind === "fill_blank" && <p>{who}: {response.texts?.some((t: string) => t) ? response.texts.map((t: string) => t || "–").join("; ") : none}{answer && <span className="block text-good">Accepted: {answer.accepted.map((a: string[]) => a.join(" or ")).join("; ")}</span>}</p>}
        {q.kind === "matching" && <ul>{q.options.left.map((l: Row) => { const text = (id?: string) => q.options.right.find((r: Row) => r.id === id)?.text; const mine = response.pairs?.[l.id]; const right = answer?.pairs?.[l.id]; return <li key={l.id}>{l.text} → {text(mine) ?? none}{right && mine !== right && <span className="text-good"> (right answer: {text(right)})</span>}</li>; })}</ul>}
        {(q.kind === "short" || q.kind === "long") && <div className="rounded-md bg-canvas px-3 py-2 whitespace-pre-line">{response.text?.trim() || none}</div>}
        {q.kind === "short" && answer?.accepted?.length > 0 && <p className="text-good">Accepted: {answer.accepted.join(" or ")}</p>}
        {q.kind === "long" && answer?.model && <p className="text-soft">Model answer: {answer.model}</p>}
      </div>
      {q.explanation && <p className="mt-2 max-w-[75ch] text-soft">{q.explanation}</p>}
      {q.feedback && <p className="mt-2 max-w-[75ch]"><span className="font-medium">Teacher:</span> {q.feedback}</p>}
    </div>
  );
}
