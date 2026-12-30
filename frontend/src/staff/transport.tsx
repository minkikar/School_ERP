import { useState } from "react";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { ago, date, plural, time, today } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Load, Meter, Notice, Person, Tag } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Form } from "../ui/form";
import { Plus } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed } from "../ui/page";
import { DataTable } from "../ui/table";
import { Register } from "./register";

export const BILL = [{ name: "month", label: "Month", kind: "month" as const, required: true, default: today().slice(0, 7) + "-01" }, { name: "due_on", label: "Due on", kind: "date" as const, required: true }];

export default function Transport() {
  const { can } = useSession();
  const write = can("transport.write");
  const routes = useApi<Row[]>("/transport/routes/overview", undefined, { every: 60_000 });
  const alerts = useApi<Row[]>("/transport/alerts");
  const [route, setRoute] = useState<Row | null>(null);
  const [adding, setAdding] = useState(false);
  const [billing, setBilling] = useState(false);
  const bill = useAction((v: Row) => api.post<Row>("/transport/bill", v), { done: (r) => `${plural(r.issued, "invoice")} issued`, onDone: () => setBilling(false), quiet: true });
  const simulate = useAction(() => api.post<Row>("/transport/positions/simulate"), { done: (r) => `Simulated positions for ${plural(r.vehicles, "vehicle")}` });
  return (
    <Page title="Transport" actions={<>{can("fees.configure") && write && <Button onClick={() => setBilling(true)}>Bill a month</Button>}{write && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setAdding(true)}>Add a rider</Button>}</>}
      aside={<Sheet title="Papers and services due">{alerts.data?.length ? <ul className="divide-y divide-rule">{alerts.data.map((a) => <li key={a.what + a.on} className="flex items-center justify-between gap-3 px-4 py-2.5"><span>{a.what}</span><Tag tone={a.late ? "bad" : "warn"}>{a.late ? "Expired" : "By"} {date(a.on)}</Tag></li>)}</ul> : <p className="px-4 pb-4 text-soft">Nothing expires in the next month.</p>}</Sheet>}>
      <Tabbed tabs={[
        { key: "routes", label: "Routes", content: () => (
          <Load query={routes}>{(rows) => !rows.length ? <Empty title="No routes yet">Add vehicles, drivers and a route, then its stops in order.</Empty> : (
            <ul className="divide-y divide-rule">{rows.map((r) => (
              <li key={r.id} className="grid gap-x-6 gap-y-3 px-4 py-4 md:grid-cols-[230px_minmax(0,1fr)]">
                <div>
                  <h3>{r.name}</h3>
                  <p className="text-soft">{r.vehicle ? `${r.vehicle}, ${r.registration_no}` : "No vehicle"}</p>
                  <p className="text-soft">{r.driver ? <>{r.driver}, <a className="font-medium text-brand" href={`tel:${r.driver_phone?.replaceAll(" ", "")}`}>{r.driver_phone}</a></> : "No driver"}</p>
                  <div className="mt-2 flex items-center gap-2.5"><span className="w-24"><Meter label={`Seats filled on ${r.name}`} value={r.seats ? (r.students / r.seats) * 100 : 0} tone={r.students > r.seats ? "bad" : "good"} /></span><span className="tabular-nums">{r.students} of {r.seats ?? "–"} seats</span></div>
                  <Button small className="mt-3" onClick={() => setRoute(r)}>See riders</Button>
                </div>
                <div>
                  <ol>{r.stops.map((s: Row) => <li key={s.id} className="flex items-baseline gap-3 border-b border-rule py-1.5"><span className="w-16 flex-none tabular-nums text-soft">{time(s.pickup_at)}</span><span className="min-w-0 flex-1 truncate">{s.name}</span><span className="text-xs text-soft">{plural(s.students, "rider")}</span></li>)}</ol>
                  {r.position && <p className="mt-2 text-xs text-soft">Last seen {ago(r.position.reported_at)} at {Number(r.position.latitude).toFixed(3)}, {Number(r.position.longitude).toFixed(3)}, {r.position.speed_kmh} km/h {r.position.is_simulated && <Tag tone="note">Simulated</Tag>}</p>}
                </div>
              </li>
            ))}</ul>
          )}</Load>
        ) },
        { key: "vehicles", label: "Vehicles", content: () => <Register resource="vehicles" /> },
        { key: "drivers", label: "Drivers and attendants", content: () => <Register resource="drivers" /> },
        { key: "stops", label: "Stops", content: () => <Register resource="route_stops" /> },
        { key: "manage", label: "Edit routes", hidden: !write, content: () => <Register resource="routes" /> },
        { key: "papers", label: "Papers", content: () => <Register resource="vehicle_documents" addLabel="Add a paper" /> },
        { key: "services", label: "Services", content: () => <Register resource="vehicle_services" addLabel="Record a service" /> },
        { key: "gps", label: "GPS", hidden: !write, content: () => <div className="space-y-4 p-4"><Notice title="No GPS provider is connected">Live positions need a tracking device and a provider's account. Until then you can fill in simulated positions to see how the screens behave. They are always labelled as simulated.</Notice><Button busy={simulate.isPending} onClick={() => simulate.mutate()}>Simulate positions</Button></div> },
      ]} />
      <Drawer wide open={route !== null} onClose={() => setRoute(null)} title={`Riders on ${route?.name ?? ""}`}>{route && <Riders route={route.id} canWrite={write} />}</Drawer>
      <Drawer open={adding} onClose={() => setAdding(false)} title="Add a rider"><AddRider onDone={() => setAdding(false)} /></Drawer>
      <Modal open={billing} onClose={() => setBilling(false)} title="Bill transport"><Form fields={BILL} submit="Issue invoices" onCancel={() => setBilling(false)} onSubmit={(v) => bill.mutateAsync(v)}><p className="text-soft">Each rider is charged the fee of their stop. Running it twice for a month adds nothing.</p></Form></Modal>
    </Page>
  );
}

function Riders({ route, canWrite }: { route: string; canWrite: boolean }) {
  const query = useApi<Row[]>(`/transport/routes/${route}/students`);
  const confirm = useConfirm();
  const end = useAction((id: string) => api.post(`/transport/allocations/${id}/end`), { done: "Seat released" });
  return <DataTable label="Riders" rows={query.data} error={query.error} columns={[{ key: "student", label: "Student", render: (r) => <Person name={r.student} detail={r.section} /> }, { key: "stop", label: "Stop" }, { key: "direction", label: "Rides", render: (r) => ({ both: "Both ways", pickup: "To school", drop: "To home" })[r.direction as "both"] }]} actions={canWrite ? (r) => <Menu label={`Actions for ${r.student}`} items={[{ label: "Stop using transport", danger: true, onSelect: async () => (await confirm({ title: `End transport for ${r.student}?`, body: "They won't be billed from next month.", action: "End transport", danger: true })) && end.mutate(r.id) }]} /> : undefined} empty={<Empty title="Nobody rides this route yet" />} />;
}

function AddRider({ onDone }: { onDone: () => void }) {
  const add = useAction((v: Row) => api.post("/transport/allocations", v), { done: "Seat allotted", onDone, quiet: true });
  return <Form fields={[{ name: "student_id", label: "Student", kind: "reference", reference: "students", required: true }, { name: "route_id", label: "Route", kind: "reference", reference: "routes", required: true }, { name: "stop_id", label: "Stop", kind: "reference", reference: "route_stops", within: { column: "route_id", field: "route_id" }, required: true }, { name: "direction", label: "Rides", kind: "choice", required: true, default: "both", choices: [["both", "Both ways"], ["pickup", "To school only"], ["drop", "To home only"]] }, { name: "starts_on", label: "From", kind: "date", default: today() }]} submit="Allot a seat" onCancel={onDone} onSubmit={(v) => add.mutateAsync(v)} />;
}

