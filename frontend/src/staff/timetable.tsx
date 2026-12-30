import { useState } from "react";
import { type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { longDate, plural, time, today } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, LinkButton, Load, Notice, Status, Tag, cx } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Form, Select, WEEKDAYS } from "../ui/form";
import { DownloadSimple, Plus } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { SectionSelect, useClassOf, useClassSubjects, useSection } from "./pickers";
import { Register } from "./register";

const DAYS = (WEEKDAYS as [string, string][]).map(([value, label]) => ({ value: Number(value), label }));
const todayIndex = () => (new Date(`${today()}T12:00:00Z`).getUTCDay() + 6) % 7;

type GridProps = { periods: Row[]; entries: Row[]; by?: "section" | "teacher"; onSlot?: (weekday: number, period: Row, entry?: Row) => void };

/** The whole week on a wide screen, one day at a time on a phone. */
export function WeekGrid({ periods, entries, by = "section", onSlot }: GridProps) {
  const used = new Set(entries.map((e) => e.weekday));
  const days = DAYS.filter((d) => d.value < 6 || used.has(6));
  const [day, setDay] = useState(todayIndex() < days.length ? todayIndex() : 0);
  const at = new Map(entries.map((e) => [`${e.weekday}:${e.period_id}`, e]));
  const face = (e: Row) => (
    <span className="block min-w-0">
      <span className="flex items-center gap-1.5 font-medium"><span aria-hidden className="size-2.5 flex-none rounded-[2px]" style={{ background: e.color }} /><span className="truncate">{e.subject}</span></span>
      <span className="block truncate text-xs text-soft">{[by === "section" ? e.teacher : e.section, e.room].filter(Boolean).join(", ") || "No teacher"}</span>
    </span>
  );
  const slot = (d: number, p: Row) => {
    const entry = at.get(`${d}:${p.id}`);
    if (!onSlot) return entry ? face(entry) : <span className="text-line">–</span>;
    return <button type="button" onClick={() => onSlot(d, p, entry)} aria-label={entry ? `Change ${entry.subject}` : `Add a lesson on ${DAYS[d].label}, ${p.name}`} className={cx("block w-full rounded-md px-1.5 py-1 text-left", entry ? "hover:bg-panel" : "text-center text-faint hover:bg-panel")}>{entry ? face(entry) : <Plus aria-hidden size={14} className="mx-auto" />}</button>;
  };
  return (
    <>
      <div className="hidden overflow-x-auto md:block">
        <table className="grid-table table-fixed min-w-[820px]" aria-label="Weekly timetable">
          <thead><tr><th className="w-28">Period</th>{days.map((d) => <th key={d.value} className={cx(d.value === todayIndex() && "!text-ink")}>{d.label}</th>)}</tr></thead>
          <tbody>
            {periods.map((p) => (
              <tr key={p.id}>
                <th scope="row" className="border-b border-rule px-3 py-2 text-left align-top"><span className="block font-medium">{p.name}</span><span className="block text-xs font-normal text-soft">{time(p.starts_at)}</span></th>
                {p.is_break ? <td colSpan={days.length} className="!py-1.5 text-center text-xs text-soft">{time(p.starts_at)} to {time(p.ends_at)}</td> : days.map((d) => <td key={d.value} className={cx("align-top", onSlot && "!px-1 !py-1", d.value === todayIndex() && "bg-brand-wash")}>{slot(d.value, p)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="md:hidden">
        <div role="tablist" aria-label="Day" className="flex border-b border-rule">{days.map((d) => <button key={d.value} type="button" role="tab" aria-selected={d.value === day} onClick={() => setDay(d.value)} className={cx("flex-1 py-2.5 text-center", d.value === day ? "border-b-[3px] border-brand font-semibold" : "text-soft")}>{d.label.slice(0, 3)}</button>)}</div>
        <ol className="divide-y divide-rule">{periods.map((p) => <li key={p.id} className="flex items-center gap-4 px-4 py-2.5"><span className="w-20 flex-none text-soft tabular-nums">{time(p.starts_at)}</span>{p.is_break ? <span className="text-soft">{p.name}</span> : <span className="min-w-0 flex-1">{slot(day, p)}</span>}</li>)}</ol>
      </div>
    </>
  );
}

export default function TimetablePage() {
  const { can } = useSession();
  const { employee_id, portal } = useMe();
  const write = can("timetable.write");
  return (
    <Page title="Timetable" actions={write && <LinkButton to="/app/timetable/cover">Arrange cover</LinkButton>}>
      <Tabbed tabs={[
        { key: "mine", label: "My week", hidden: portal !== "teacher" || !employee_id, content: () => <Mine /> },
        { key: "week", label: portal === "teacher" ? "Sections" : "Week", content: () => <Editor write={write} /> },
        { key: "periods", label: "Period times", hidden: !write, content: () => <Register resource="periods" /> },
        { key: "rooms", label: "Rooms", hidden: !write, content: () => <Register resource="rooms" /> },
      ]} />
    </Page>
  );
}

function Mine() {
  const { employee_id } = useMe();
  const versions = useApi<Row[]>("/timetables");
  const current = versions.data?.find((t) => t.status === "published");
  const grid = useApi(current ? `/timetables/${current.id}/grid` : null, { employee_id });
  if (versions.data && !current) return <Empty title="The timetable isn't published yet" />;
  return <Load query={grid}>{(d) => <WeekGrid periods={d.periods} entries={d.entries} by="teacher" />}</Load>;
}

function Editor({ write }: { write: boolean }) {
  const [{ version, section: picked, teacher }, set] = useFilters({ version: "", section: "", teacher: "" });
  const open = useSection(picked);
  const section = teacher ? "" : open;
  const versions = useApi<Row[]>("/timetables");
  const teachers = useApi<Row[]>(write ? "/teachers" : null);
  const current = versions.data?.find((t) => t.id === version) ?? versions.data?.find((t) => t.status === "published") ?? versions.data?.[0];
  const scope = teacher ? { employee_id: teacher } : { section_id: section };
  const grid = useApi(current && (section || teacher) ? `/timetables/${current.id}/grid` : null, scope);
  const draft = write && current?.status === "draft";
  const issues = useApi<Row[]>(draft ? `/timetables/${current?.id}/issues` : null);
  const [slot, setSlot] = useState<{ weekday: number; period: Row; entry?: Row } | null>(null);
  const [copying, setCopying] = useState(false);
  const confirm = useConfirm();
  const create = useAction((values: Row) => api.post<Row>("/timetables", values), { done: "Draft created", onDone: (t) => { setCopying(false); set({ version: t.id }); }, quiet: true });
  const fill = useAction(() => api.post<Row>(`/timetables/${current?.id}/fill`, {}), { done: (r) => (r.added || r.missed ? `${plural(r.added, "lesson")} placed${r.missed ? `, ${r.missed} had no free slot` : ""}` : "There were no gaps to fill") });
  const publish = useAction(() => api.post(`/timetables/${current?.id}/publish`), { done: "Timetable published" });
  const remove = useAction(() => api.delete(`/timetables/${current?.id}`), { done: "Draft deleted", onDone: () => set({ version: "" }) });
  const warnings = issues.data?.filter((i) => i.level === "warning").length ?? 0;

  if (versions.data && !versions.data.length) return <><Empty title="No timetable yet" action={write && <Button look="primary" onClick={() => setCopying(true)}>Create the first draft</Button>}>Add period times first, then create a draft. Satrika can fill it from who teaches what.</Empty><NewDraft open={copying} onClose={() => setCopying(false)} onSubmit={(v) => create.mutateAsync(v)} /></>;
  return (
    <>
      <Toolbar>
        {write && versions.data && versions.data.length > 1 && <Select aria-label="Version" className="!w-auto" choices={versions.data.map((t) => [t.id, `${t.name} (${t.status})`])} value={current?.id ?? ""} onChange={(event) => set({ version: event.target.value })} />}
        <SectionSelect value={section} onChange={(value) => set({ section: value, teacher: "" })} />
        {write && <Select aria-label="Teacher" className="!w-auto" empty="or a teacher" choices={teachers.data?.map((t) => [t.id, t.full_name]) ?? []} value={teacher} onChange={(event) => set({ teacher: event.target.value, section: "" })} />}
        <span className="ml-auto flex flex-wrap items-center gap-2">
          {current && write && <Status value={current.status} />}
          {current && (section || teacher) && <Button icon={<DownloadSimple size={17} />} onClick={() => void openFile(`/timetables/${current.id}/pdf`, scope)}>PDF</Button>}
          {draft && <Button busy={fill.isPending} onClick={() => fill.mutate()}>Fill the gaps</Button>}
          {draft && <Button look="primary" busy={publish.isPending} onClick={async () => (await confirm({ title: "Publish this timetable?", body: "Teachers, students and parents will see it straight away. The current one is archived.", action: "Publish" })) && publish.mutate()}>Publish</Button>}
          {write && <Menu items={[{ label: "Copy to a new draft", onSelect: () => setCopying(true) }, draft && { label: "Delete this draft", danger: true, onSelect: async () => (await confirm({ title: "Delete this draft?", action: "Delete", danger: true })) && remove.mutate() }]} />}
        </span>
      </Toolbar>
      {draft && issues.data && issues.data.length > 0 && (
        <details className="border-b border-rule px-4 py-2.5">
          <summary className="font-medium"><Tag tone={warnings ? "warn" : "note"}>{plural(issues.data.length, "thing")} to check before publishing</Tag></summary>
          <ul className="mt-2 max-h-52 list-disc space-y-0.5 overflow-y-auto pl-5 text-soft">{issues.data.map((i) => <li key={i.text}>{i.text}</li>)}</ul>
        </details>
      )}
      {!section && !teacher ? <Empty title="Choose a section">{write ? "Or choose a teacher to see their week." : "You can see the sections you teach."}</Empty> : (
        <Load query={grid} rows={9}>{(d) => <WeekGrid periods={d.periods} entries={d.entries} by={teacher ? "teacher" : "section"} onSlot={draft && section ? (weekday, period, entry) => setSlot({ weekday, period, entry }) : undefined} />}</Load>
      )}
      {current?.status === "published" && write && section && <p className="border-t border-rule px-4 py-3 text-soft">This timetable is in use, so it can't be edited. Copy it to a new draft to plan changes.</p>}
      <NewDraft open={copying} onClose={() => setCopying(false)} source={current} onSubmit={(v) => create.mutateAsync(v)} />
      <SlotEditor timetable={current?.id} section={section} slot={slot} onClose={() => setSlot(null)} />
    </>
  );
}

function NewDraft({ open, onClose, source, onSubmit }: { open: boolean; onClose: () => void; source?: Row; onSubmit: (v: Row) => Promise<unknown> }) {
  return <Modal open={open} onClose={onClose} title="New draft timetable"><Form fields={[{ name: "name", label: "Name", required: true, placeholder: "Timetable from January" }, ...(source ? [{ name: "copy", label: `Start from “${source.name}”`, kind: "boolean" as const, default: true }] : [])]} submit="Create draft" onCancel={onClose} onSubmit={({ copy, ...v }) => onSubmit({ ...v, copy_from: copy ? source?.id : null })} /></Modal>;
}

function SlotEditor({ timetable, section, slot, onClose }: { timetable?: string; section: string; slot: { weekday: number; period: Row; entry?: Row } | null; onClose: () => void }) {
  const klass = useClassOf(section);
  const subjects = useClassSubjects(klass?.id);
  const teachers = useApi<Row[]>("/teachers").data ?? [];
  const put = useAction((values: Row) => api.put(`/timetables/${timetable}/slot`, { ...values, section_id: section, weekday: slot?.weekday, period_id: slot?.period.id }), { done: "Lesson saved", onDone: onClose, quiet: true });
  const clear = useAction(() => api.delete(`/timetables/${timetable}/slot/${slot?.entry?.id}`), { done: "Lesson removed", onDone: onClose });
  return (
    <Drawer open={slot !== null} onClose={onClose} title={slot ? `${DAYS[slot.weekday].label}, ${slot.period.name}` : ""}>
      {slot && <Form values={slot.entry} fields={[{ name: "subject_id", label: "Subject", kind: "choice", required: true, choices: subjects.map((s) => [s.subject_id, s.name]) }, { name: "employee_id", label: "Teacher", kind: "choice", choices: teachers.map((t) => [t.id, t.full_name]) }, { name: "room_id", label: "Room", kind: "reference", reference: "rooms" }]} submit="Save lesson" onCancel={onClose} onSubmit={(v) => put.mutateAsync({ employee_id: null, room_id: null, ...v })} />}
      {slot?.entry && <p className="px-5 pb-5"><Button look="quiet" className="!text-bad" onClick={() => clear.mutate()}>Remove this lesson</Button></p>}
    </Drawer>
  );
}

/** Lessons without a teacher today, each with free teachers who could step in. */
export function Cover() {
  const [{ on }, set] = useFilters({ on: today() });
  const query = useApi<Row[]>("/timetable/cover", { on });
  const teachers = useApi<Row[]>("/teachers").data ?? [];
  const assign = useAction((values: Row) => api.post("/timetable/cover", { ...values, date: on, note: "" }), { done: "Cover arranged. The teacher has been told." });
  const left = query.data?.filter((l) => !l.substitute_id).length ?? 0;
  return (
    <Page title="Arrange cover" back={{ to: "/app/timetable", label: "Timetable" }} intro={longDate(on)}>
      <Sheet title={query.data?.length ? (left ? `${plural(left, "lesson")} still without a teacher` : "Every lesson is covered") : undefined}>
        <Toolbar><label className="flex items-center gap-2">Date <input type="date" className="control !w-auto" value={on} onChange={(event) => set({ on: event.target.value })} /></label></Toolbar>
        <Load query={query}>
          {(rows) => !rows.length ? <Empty title="Nobody who teaches is away">Teachers show up here when they are marked absent or have approved leave.</Empty> : (
            <ul className="divide-y divide-rule">
              {rows.map((l) => (
                <li key={l.id} className="grid gap-3 px-4 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
                  <div><p className="font-medium">{l.section}, {l.subject}</p><p className="text-soft">{l.period}, for {l.teacher}</p>{l.substitute && <Tag tone="good">{l.substitute} is covering</Tag>}</div>
                  <div className="flex flex-wrap items-center gap-2">
                    {l.suggestions.slice(0, 3).map((t: Row) => <Button key={t.id} small look={t.id === l.substitute_id ? "primary" : "plain"} aria-pressed={t.id === l.substitute_id} title={`${plural(t.lessons, "lesson")} that day${t.same_subject ? ", teaches this subject" : ""}`} onClick={() => assign.mutate({ entry_id: l.id, substitute_id: t.id })}>{t.name}{t.same_subject && <Tag tone="good" icon={false}>{l.subject}</Tag>}</Button>)}
                    {!l.suggestions.length && <Notice tone="warn">No teacher is free in this period.</Notice>}
                    <Select aria-label="Someone else" className="!w-44" empty="Someone else…" choices={teachers.filter((t) => t.id !== l.employee_id).map((t) => [t.id, t.full_name])} value="" onChange={(event) => event.target.value && assign.mutate({ entry_id: l.id, substitute_id: event.target.value })} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Load>
      </Sheet>
    </Page>
  );
}
