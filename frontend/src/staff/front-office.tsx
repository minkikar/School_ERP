import { useState } from "react";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { clock, count, words } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Figures, LinkButton, Load, Notice, Status, Tag } from "../ui/basic";
import { Drawer, useConfirm } from "../ui/feedback";
import { Form, Lookup } from "../ui/form";
import { Page, Sheet, Tabbed } from "../ui/page";
import { Register } from "./register";

export default function FrontOffice() {
  const { can } = useSession();
  const write = can("front_office.write");
  const today = useApi("/front-office/today", undefined, { every: 60_000 });
  const [open, setOpen] = useState<"visitor" | "pass" | null>(null);
  const close = () => setOpen(null);
  const confirm = useConfirm();
  const arrive = useAction((v: Row) => api.post("/front-office/visitors", { ...v, arrived_at: new Date().toISOString() }), { done: "Visitor signed in", onDone: close, quiet: true });
  const leave = useAction((id: string) => api.post(`/front-office/visitors/${id}/leave`), { done: "Visitor signed out" });
  const use = useAction((id: string) => api.post(`/front-office/gate-passes/${id}/use`), { done: "Student has left. The family has been told." });
  const meet = useAction(({ id, status }: Row) => api.patch(`/front-office/appointments/${id}`, { status }), { done: "Saved" });
  return (
    <Page title="Front office" actions={write && <><Button look="primary" onClick={() => setOpen("visitor")}>Sign in a visitor</Button><Button onClick={() => setOpen("pass")}>Gate pass</Button></>}>
      <Load query={today} rows={6}>
        {(d) => (
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <Sheet title="In the building now">{d.inside.length ? <ul className="divide-y divide-rule">{d.inside.map((v: Row) => <li key={v.id} className="flex items-center justify-between gap-3 px-4 py-2.5"><span className="min-w-0"><span className="font-medium">{v.full_name}</span> {v.badge_no && <Tag>{v.badge_no}</Tag>}<span className="block text-xs text-soft">{[words(v.purpose), v.meeting && `to meet ${v.meeting}`, `since ${clock(v.arrived_at)}`].filter(Boolean).join(", ")}</span></span>{write && <Button small onClick={() => leave.mutate(v.id)}>Sign out</Button>}</li>)}</ul> : <p className="px-4 pb-4 text-soft">No visitors inside.</p>}</Sheet>
            <Sheet title="Gate passes to use">{d.gate_passes.length ? <ul className="divide-y divide-rule">{d.gate_passes.map((g: Row) => <li key={g.id} className="flex items-center justify-between gap-3 px-4 py-2.5"><span className="min-w-0"><span className="font-medium">{g.labels.student_id}</span><span className="block text-xs text-soft">{g.number}. With {g.collected_by}. {g.reason}</span></span>{write && <Button small look="primary" onClick={async () => (await confirm({ title: `Has ${g.labels.student_id} left?`, body: `Check that ${g.collected_by} is the person collecting. The family is told straight away.`, action: "Yes, has left" })) && use.mutate(g.id)}>Left</Button>}</li>)}</ul> : <p className="px-4 pb-4 text-soft">None waiting.</p>}</Sheet>
            <Sheet title="Appointments today">{d.appointments.length ? <ul className="divide-y divide-rule">{d.appointments.map((a: Row) => <li key={a.id} className="flex items-center gap-3 px-4 py-2.5"><span className="w-18 flex-none font-medium tabular-nums">{clock(a.starts_at)}</span><span className="min-w-0 flex-1"><span className="font-medium">{a.visitor_name}</span><span className="block text-xs text-soft">{a.purpose}. With {a.labels.employee_id || "anyone"}</span></span>{a.status === "booked" && write ? <Button small onClick={() => meet.mutate({ id: a.id, status: "arrived" })}>Arrived</Button> : <Status value={a.status} />}</li>)}</ul> : <p className="px-4 pb-4 text-soft">None booked for today.</p>}</Sheet>
            <Sheet title="Today"><Figures items={[{ label: "Visitors", value: count(d.visitors_today) }, { label: "Parcels to collect", value: count(d.parcels_waiting), to: "?tab=parcels" }, { label: "Calls to return", value: count(d.calls_to_return), to: "?tab=calls" }]} /><p className="px-4 pb-4"><LinkButton small to="/app/admissions?tab=enquiries">Admission enquiries</LinkButton></p></Sheet>
          </div>
        )}
      </Load>
      <Tabbed tabs={[
        { key: "visitors", label: "Visitors", content: () => <Register resource="visitors" /> }, { key: "passes", label: "Gate passes", content: () => <Register resource="gate_passes" columns={["student_id", "number", "collected_by", "reason", "status"]} onRow={() => undefined} /> },
        { key: "appointments", label: "Appointments", content: () => <Register resource="appointments" /> }, { key: "calls", label: "Calls", content: () => <Register resource="call_logs" addLabel="Record a call" /> }, { key: "parcels", label: "Parcels", content: () => <Register resource="parcels" addLabel="Record a parcel" /> },
      ]} />
      <Drawer open={open === "visitor"} onClose={close} title="Sign in a visitor"><Form fields={[{ name: "full_name", label: "Name", required: true, half: true }, { name: "phone", label: "Phone", kind: "phone", required: true }, { name: "purpose", label: "Purpose", kind: "choice", required: true, default: "parent", choices: ["parent", "admission", "vendor", "interview", "official", "other"] }, { name: "meeting", label: "To meet", half: true }, { name: "badge_no", label: "Badge", half: true, max_length: 20 }, { name: "vehicle_no", label: "Vehicle", half: true, max_length: 20 }]} submit="Sign in" onCancel={close} onSubmit={(v) => arrive.mutateAsync(v)} /></Drawer>
      <Drawer open={open === "pass"} onClose={close} title="Gate pass"><GatePass onDone={close} /></Drawer>
    </Page>
  );
}

/** Shows who the family has approved before a pass can be written. */
function GatePass({ onDone }: { onDone: () => void }) {
  const [student, setStudent] = useState("");
  const [who, setWho] = useState<Row | null>(null);
  const people = useApi<Row[]>(student ? `/front-office/pickup/${student}` : null);
  const issue = useAction((v: Row) => api.post("/front-office/gate-passes", { ...v, student_id: student }), { done: "Gate pass issued", onDone, quiet: true });
  return (
    <div>
      <div className="space-y-4 px-5 pb-4">
        <label className="block"><span className="mb-1 block font-medium">Student</span><Lookup table="students" value={student} onChange={(id) => { setStudent(id); setWho(null); }} placeholder="Name or admission number" /></label>
        {people.data && <div><p className="mb-1 font-medium">Who may collect them</p><ul className="space-y-1.5">{people.data.map((p) => <li key={p.name}><button type="button" disabled={!p.allowed} aria-pressed={who?.name === p.name} onClick={() => setWho(p)} className="flex w-full items-center justify-between gap-3 rounded-md border border-line px-3 py-2 text-left hover:bg-canvas aria-pressed:border-brand aria-pressed:bg-brand-wash disabled:opacity-70"><span>{p.name}<span className="block text-xs text-soft">{words(p.relation)}, {p.phone}</span></span>{p.allowed ? <Tag tone="good">Approved</Tag> : <Tag tone="bad">Not allowed</Tag>}</button></li>)}</ul></div>}
        {people.data && !who && <Notice tone="warn">If someone else has come, phone the family first and write the reason clearly.</Notice>}
      </div>
      {student && <Form key={who?.name ?? "other"} values={who ? { collected_by: who.name, relation: words(who.relation), phone: who.phone } : null} fields={[{ name: "collected_by", label: "Collected by", required: true, half: true }, { name: "relation", label: "Relation", half: true }, { name: "phone", label: "Phone", kind: "phone" }, { name: "reason", label: "Reason for leaving early", kind: "long_text", required: true, max_length: 300 }]} submit="Issue gate pass" onCancel={onDone} onSubmit={(v) => issue.mutateAsync(v)} />}
      {!student && <Empty title="Choose the student first" />}
    </div>
  );
}
