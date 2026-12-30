import { useState } from "react";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { dateTime, plural, today } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Load, Meter, Status, cx } from "../ui/basic";
import { Modal, useConfirm } from "../ui/feedback";
import { Form, Select } from "../ui/form";
import { Bed, Plus } from "../ui/icons";
import { Page, Tabbed, Toolbar } from "../ui/page";
import { Register } from "./register";
import { BILL } from "./transport";

export default function Hostel() {
  const { can } = useSession();
  const write = can("hostel.write");
  const query = useApi<Row[]>("/hostel/overview");
  const [billing, setBilling] = useState(false);
  const bill = useAction((v: Row) => api.post<Row>("/hostel/bill", v), { done: (r) => `${plural(r.issued, "invoice")} issued`, onDone: () => setBilling(false), quiet: true });
  return (
    <Page title="Hostel" actions={can("fees.configure") && write && <Button onClick={() => setBilling(true)}>Bill a month</Button>}>
      <Tabbed tabs={[
        { key: "beds", label: "Beds", content: () => <Load query={query} rows={8}>{(rows) => (rows.length ? <Beds hostels={rows} canWrite={write} /> : <Empty title="No hostel yet">Add a hostel under “Hostels”, then add its rooms.</Empty>)}</Load> },
        { key: "night", label: "Night register", content: () => <Load query={query}>{(rows) => (rows.length ? <Night hostels={rows} canWrite={write} /> : <Empty title="No hostel yet" />)}</Load> },
        { key: "leave", label: "Leave", content: () => <LeaveList canWrite={write} /> },
        { key: "visitors", label: "Visitors", content: () => <Register resource="hostel_visitors" addLabel="Record a visitor" /> },
        { key: "mess", label: "Mess menu", content: () => <Register resource="mess_menus" addLabel="Add a meal" /> },
        { key: "hostels", label: "Hostels", content: () => <Register resource="hostels" /> },
      ]} />
      <Modal open={billing} onClose={() => setBilling(false)} title="Bill the hostel"><Form fields={BILL} submit="Issue invoices" onCancel={() => setBilling(false)} onSubmit={(v) => bill.mutateAsync(v)} /></Modal>
    </Page>
  );
}

function Beds({ hostels, canWrite }: { hostels: Row[]; canWrite: boolean }) {
  const [bed, setBed] = useState<Row | null>(null);
  const [rooms, setRooms] = useState<Row | null>(null);
  const confirm = useConfirm();
  const put = useAction((v: Row) => api.post("/hostel/allocations", { ...v, bed_id: bed?.id }), { done: "Bed allotted", onDone: () => setBed(null), quiet: true });
  const end = useAction((id: string) => api.post(`/hostel/allocations/${id}/end`), { done: "Bed released" });
  const add = useAction((v: Row) => api.post<Row>("/hostel/rooms/bulk", { hostel_id: rooms?.id, floor: v.floor, beds: v.beds, names: v.names.split(/[\s,]+/).filter(Boolean) }), { done: "Rooms added", onDone: () => setRooms(null), quiet: true });
  return (
    <div className="divide-y divide-line">
      {hostels.map((h) => (
        <section key={h.id} className="px-4 py-4">
          <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2"><h3>{h.name}</h3><span className="w-32"><Meter label={`Beds filled in ${h.name}`} value={h.beds ? (h.occupied / h.beds) * 100 : 0} /></span><span className="text-soft">{h.occupied} of {plural(h.beds, "bed")} filled</span>{canWrite && <Button small className="ml-auto" icon={<Plus size={13} weight="bold" />} onClick={() => setRooms(h)}>Add rooms</Button>}</div>
          <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
            {h.rooms.map((r: Row) => (
              <div key={r.id}>
                <p className="mb-1 font-medium">Room {r.name}</p>
                <ul className="space-y-1">{r.beds.map((b: Row) => (
                  <li key={b.id}><button type="button" disabled={!canWrite || !b.is_usable} onClick={async () => { if (!b.student_id) setBed({ ...b, room: r.name, hostel: h.name }); else if (await confirm({ title: `Release ${b.student}'s bed?`, body: `${b.name}, room ${r.name}.`, action: "Release bed", danger: true })) end.mutate(b.allocation_id); }} className={cx("flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left", b.student_id ? "bg-brand-wash" : "border border-dashed border-line text-soft hover:bg-canvas")}><Bed aria-hidden size={16} className="flex-none" /><span className="truncate">{b.student ?? (b.is_usable ? "Free" : "Not in use")}</span></button></li>
                ))}</ul>
              </div>
            ))}
          </div>
        </section>
      ))}
      <Modal open={bed !== null} onClose={() => setBed(null)} title={bed ? `${bed.hostel}, room ${bed.room}, ${bed.name}` : ""}><Form fields={[{ name: "student_id", label: "Student", kind: "reference", reference: "students", required: true }, { name: "started_on", label: "From", kind: "date", default: today() }]} submit="Allot bed" onCancel={() => setBed(null)} onSubmit={(v) => put.mutateAsync(v)} /></Modal>
      <Modal open={rooms !== null} onClose={() => setRooms(null)} title={`Add rooms to ${rooms?.name}`}><Form fields={[{ name: "names", label: "Room numbers", kind: "long_text", required: true, placeholder: "201, 202, 203", help: "Separate them with commas." }, { name: "floor", label: "Floor", kind: "integer", default: 0, required: true }, { name: "beds", label: "Beds in each", kind: "integer", default: 3, min: 1, max: 20, required: true }]} submit="Add rooms" onCancel={() => setRooms(null)} onSubmit={(v) => add.mutateAsync(v)} /></Modal>
    </div>
  );
}

const NIGHT: [string, string][] = [["present", "Present"], ["absent", "Absent"], ["on_leave", "On leave"]];

function Night({ hostels, canWrite }: { hostels: Row[]; canWrite: boolean }) {
  const [hostel, setHostel] = useState<string>(hostels[0].id);
  const [on, setOn] = useState(today());
  const query = useApi("/hostel/night", { hostel_id: hostel, on });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const save = useAction(() => api.post("/hostel/night", { hostel_id: hostel, date: on, rows: query.data?.students.map((s: Row) => ({ student_id: s.id, status: edits[s.id] ?? s.status })) }), { done: "Night register saved", onDone: () => setEdits({}) });
  return (
    <>
      <Toolbar><Select aria-label="Hostel" className="!w-auto" choices={hostels.map((h) => [h.id, h.name])} value={hostel} onChange={(event) => { setHostel(event.target.value); setEdits({}); }} /><input type="date" aria-label="Date" className="control !w-auto" value={on} max={today()} onChange={(event) => { setOn(event.target.value); setEdits({}); }} />{canWrite && <Button look="primary" className="ml-auto" busy={save.isPending} onClick={() => save.mutate()}>Save register</Button>}</Toolbar>
      <Load query={query}>{(d) => !d.students.length ? <Empty title="Nobody lives here yet" /> : <ul className="divide-y divide-rule">{d.students.map((s: Row) => { const value = edits[s.id] ?? s.status; return <li key={s.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5"><span className="min-w-44 flex-1"><span className="font-medium">{s.name}</span><span className="block text-xs text-soft">Room {s.room}, {s.bed}</span></span><span role="group" aria-label={`Status of ${s.name}`} className="flex gap-1">{NIGHT.map(([key, label]) => <button key={key} type="button" disabled={!canWrite} aria-pressed={value === key} onClick={() => setEdits({ ...edits, [s.id]: key })} className={cx("min-h-9 rounded-md border px-3 font-medium", value === key ? (key === "absent" ? "border-bad bg-bad text-white" : "border-brand bg-brand-wash text-brand") : "border-line text-soft hover:bg-canvas")}>{label}</button>)}</span></li>; })}</ul>}</Load>
    </>
  );
}

const STEPS: Record<string, [string, string][]> = { pending: [["approved", "Approve"], ["rejected", "Decline"]], approved: [["out", "Has left"], ["rejected", "Cancel"]], out: [["returned", "Has returned"]] };

function LeaveList({ canWrite }: { canWrite: boolean }) {
  const move = useAction(({ id, status }: Row) => api.post(`/hostel/leaves/${id}/move`, { status }), { done: "Saved. The family has been told." });
  return <Register resource="hostel_leaves" addLabel="Ask for leave" columns={["student_id", "leaves_at", "returns_at", "destination", "status"]} show={{ leaves_at: (r) => dateTime(r.leaves_at), returns_at: (r) => dateTime(r.returns_at), status: (r) => <Status value={r.status} /> }} onRow={() => undefined} rowActions={(r) => (canWrite ? (STEPS[r.status] ?? []).map(([status, label]) => ({ label, onSelect: () => move.mutate({ id: r.id, status }) })) : [])} />;
}

