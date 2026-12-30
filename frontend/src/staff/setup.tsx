import { type ReactNode, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { plural, today } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Load, LinkButton, Meter, Notice, Tag, cx } from "../ui/basic";
import { Drawer } from "../ui/feedback";
import { Form } from "../ui/form";
import { Check } from "../ui/icons";
import { Page, Sheet } from "../ui/page";
import { EVIDENCE } from "./academics";
import { Importer } from "./register";

const yearStart = () => { const now = today(); return `${Number(now.slice(5, 7)) >= 4 ? now.slice(0, 4) : Number(now.slice(0, 4)) - 1}-04-01`; };
const LEVELS: [string, string][] = [["-2", "Nursery"], ["-1", "LKG"], ["0", "UKG"], ...Array.from({ length: 12 }, (_, i): [string, string] => [String(i + 1), `Class ${i + 1}`])];

/** Ten short steps in the order that saves the most typing. Any step can wait. */
export default function Setup() {
  const { reload } = useSession();
  const navigate = useNavigate();
  const [search, setSearch] = useSearchParams();
  const query = useApi("/setup");
  const finish = useAction(() => api.post("/setup/complete"), { done: "Your school is ready", onDone: () => { void reload(); navigate("/app"); } });
  return (
    <Page title="Set up your school" intro="Do these in any order. Everything is saved as you go, and you can come back to it.">
      <Load query={query} rows={9}>
        {(d) => {
          const steps: Row[] = d.steps;
          const open = search.get("step") ?? steps.find((s) => !s.done && !s.optional)?.key ?? steps.find((s) => !s.done)?.key ?? steps[0].key;
          const done = steps.filter((s) => s.done).length;
          const go = (key: string) => setSearch({ step: key });
          const at = steps.findIndex((s) => s.key === open);
          const step = steps[at] ?? steps[0];
          const next = () => go((steps.slice(at + 1).find((s) => !s.done) ?? steps[Math.min(at + 1, steps.length - 1)]).key);
          return (
            <div className="grid items-start gap-6 lg:grid-cols-[290px_minmax(0,1fr)]">
              <section className="hang bg-paper">
                <div className="px-4 pt-3 pb-3"><p className="mb-1.5">{done} of {steps.length} done</p><Meter label="Setup progress" value={(done / steps.length) * 100} /></div>
                <ol className="border-t border-rule">{steps.map((s, i) => <li key={s.key}><button type="button" aria-current={s.key === step.key ? "step" : undefined} onClick={() => go(s.key)} className={cx("flex w-full items-center gap-3 border-b border-rule px-4 py-2.5 text-left", s.key === step.key ? "bg-brand-wash" : "hover:bg-canvas")}><span className={cx("flex size-6 flex-none items-center justify-center rounded-full text-xs font-semibold tabular-nums", s.done ? "bg-good text-white" : "bg-panel")}>{s.done ? <Check aria-label="Done" size={13} weight="bold" /> : i + 1}</span><span className="min-w-0"><span className="block font-medium">{s.title}</span>{(s.detail || s.optional) && <span className="block truncate text-xs text-soft">{s.detail || "Optional"}</span>}</span></button></li>)}</ol>
                {!d.completed_at && <div className="p-4"><Button look="primary" className="w-full" disabled={!d.ready} busy={finish.isPending} onClick={() => finish.mutate()}>Finish setup</Button>{!d.ready && <p className="mt-2 text-xs text-soft">Finish the first five steps first.</p>}</div>}
              </section>
              <Sheet title={step.title} actions={step.done && <Tag tone="good">Done</Tag>}><Step key={step.key} step={step} counts={d.counts} onNext={next} /></Sheet>
            </div>
          );
        }}
      </Load>
    </Page>
  );
}

const Lead = ({ children }: { children: ReactNode }) => <p className="max-w-[62ch] px-5 pb-4 text-soft">{children}</p>;
const Foot = ({ children }: { children: ReactNode }) => <div className="flex flex-wrap gap-2 px-5 pb-5">{children}</div>;

function Step({ step, counts, onNext }: { step: Row; counts: Row; onNext: () => void }) {
  const { school } = useMe();
  const { reload } = useSession();
  const [importing, setImporting] = useState<"students" | "employees" | null>(null);
  const boards = useApi<Row[]>(step.key === "board" ? "/boards" : null);
  const [code, setCode] = useState(school?.board_code ?? "");
  // The everyday lists come with the first year, because fees, leave and the timetable all need them.
  const year = useAction(async (v: Row) => { await api.post("/setup/year", v); await api.post("/setup/defaults"); }, { done: "Academic year created, with period times, fee heads and leave types", onDone: () => { void reload(); onNext(); }, quiet: true });
  const classes = useAction((v: Row) => api.post("/setup/classes", v), { done: "Classes, sections and subjects created", onDone: onNext, quiet: true });
  const board = useAction((board_code: string) => api.post("/academics/apply-board", { board_code }), { done: "Rules added. Check them before results are published.", onDone: onNext });
  const skip = <Button look="quiet" onClick={onNext}>{step.done ? "Next step" : "Do this later"}</Button>;
  const chosen = boards.data?.find((b) => b.code === code);
  const evidence = chosen && EVIDENCE[chosen.evidence];

  switch (step.key) {
    case "year": {
      const start = yearStart();
      const first = Number(start.slice(0, 4));
      return <><Lead>Most Indian schools run from April to March. Attendance, fees and examinations all belong to a year.</Lead><Form fields={[{ name: "name", label: "Name", required: true, half: true, default: `${first}-${String(first + 1).slice(2)}` }, { name: "starts_on", label: "Starts on", kind: "date", required: true, default: start }, { name: "ends_on", label: "Ends on", kind: "date", required: true, default: `${first + 1}-03-31` }]} submit="Create the year" onSubmit={(v) => year.mutateAsync(v)} /></>;
    }
    case "classes": return <><Lead>Create every class at once. You can rename, add or remove them later.</Lead><Form fields={[{ name: "from_level", label: "From", kind: "choice", required: true, choices: LEVELS, default: "1" }, { name: "to_level", label: "To", kind: "choice", required: true, choices: LEVELS, default: "10" }, { name: "sections", label: "Sections in each class", required: true, half: true, default: "A, B", help: "Separate with commas." }, { name: "capacity", label: "Seats in each section", kind: "integer", required: true, default: 40, min: 1, max: 200 }, { name: "with_subjects", label: "Add the usual subjects too", kind: "boolean", default: true }]} submit="Create classes" onSubmit={(v) => classes.mutateAsync({ ...v, from_level: Number(v.from_level), to_level: Number(v.to_level), sections: String(v.sections).split(",").map((s) => s.trim()).filter(Boolean) })} /></>;
    case "board": return (
      <>
        <Lead>This fills in how marks are divided, grades and pass rules. Every number can be changed under Classes and subjects.</Lead>
        <div className="space-y-4 px-5 pb-5">
          <label className="block max-w-md"><span className="mb-1 block font-medium">Board</span><select className="control" value={code} onChange={(event) => setCode(event.target.value)}><option value="">Choose…</option>{boards.data?.map((b) => <option key={b.code} value={b.code}>{b.name}</option>)}</select></label>
          {evidence && <Notice tone={evidence.tone} title={evidence.title}>{evidence.body} {chosen.source_note}</Notice>}
          <div className="flex gap-2"><Button look="primary" disabled={!code} busy={board.isPending} onClick={() => board.mutate(code)}>Use these rules</Button>{skip}</div>
        </div>
      </>
    );
    case "students": return <><Lead>Bring your current list from Excel. Satrika checks every row first and shows each problem. Nothing is saved until all rows are right.</Lead><Foot><Button look="primary" onClick={() => setImporting("students")}>Import students</Button><LinkButton to="/app/students/new">Add one student</LinkButton>{skip}</Foot><ImportDrawer kind={importing} onClose={() => setImporting(null)} /></>;
    case "staff": return <><Lead>Import your staff, or add them one at a time. Then invite each person to sign in from their page.</Lead><Foot><Button look="primary" onClick={() => setImporting("employees")}>Import staff</Button><LinkButton to="/app/staff">Add staff one by one</LinkButton>{skip}</Foot><ImportDrawer kind={importing} onClose={() => setImporting(null)} /></>;
    default: {
      const place = PLACES[step.key] ?? { to: "/app", text: "Open this part of Satrika.", action: "Open" };
      return <><Lead>{place.text}{step.key === "timetable" && counts.teaching > 0 && ` ${plural(counts.teaching, "subject")} already ${counts.teaching === 1 ? "has" : "have"} a teacher.`}</Lead><Foot><LinkButton look="primary" to={place.to}>{place.action}</LinkButton>{skip}</Foot></>;
    }
  }
}

const PLACES: Record<string, { to: string; text: string; action: string }> = {
  profile: { to: "/app/settings", text: "Address, phone, principal, affiliation number and logo. They are printed on receipts, certificates and report cards.", action: "Fill in school details" },
  subjects: { to: "/app/academics?tab=class-subjects", text: "The usual subjects were added with your classes. Check them, add your own, and set how many periods a week each one gets.", action: "Check subjects" },
  fees: { to: "/app/fees?tab=structures", text: "Say what each class pays and when, then issue invoices for everyone in one step.", action: "Create a fee structure" },
  timetable: { to: "/app/timetable", text: "First say who teaches each subject, under Classes and subjects. Then create a draft and let Satrika fill it. Adjust it and publish.", action: "Open the timetable" },
  branding: { to: "/app/settings", text: "Add your logo. It appears in the app and on every printed document.", action: "Add a logo" },
};

const COLUMNS = {
  students: { path: "/students/import", template: "/students/import/template", noun: "student", columns: [["Full name", 1], ["Gender", 1], ["Date of birth", 1], ["Class", 1], ["Section", 1], ["Guardian name", 1], ["Guardian phone", 1], ["Admission no.", 0], ["Roll no.", 0], ["Relation", 0], ["Address", 0]] },
  employees: { path: "/employees/import", template: undefined, noun: "staff member", columns: [["Full name", 1], ["Employee no", 1], ["Phone", 0], ["Email", 0], ["Is teaching", 0], ["Joined on", 1], ["Department", 0], ["Designation", 0]] },
};

function ImportDrawer({ kind, onClose }: { kind: "students" | "employees" | null; onClose: () => void }) {
  const c = kind && COLUMNS[kind];
  return <Drawer open={kind !== null} onClose={onClose} title={kind === "students" ? "Import students" : "Import staff"}>{c && <Importer path={c.path} template={c.template} noun={c.noun} columns={c.columns.map(([label, required]) => ({ label: label as string, required: Boolean(required) }))} onDone={onClose} />}</Drawer>;
}
