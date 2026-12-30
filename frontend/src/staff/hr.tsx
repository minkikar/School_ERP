import { useState } from "react";
import { type Paged, type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, dayMonth, money, moneyShort, monthYear, plural, today } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Figures, IconButton, Load, Meter, Notice, Person, Status } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { type FieldSpec, Form, Input, Select } from "../ui/form";
import { DownloadSimple, Plus, Printer, X } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Register } from "./register";

const LEAVE: FieldSpec[] = [
  { name: "leave_type_id", label: "Type of leave", kind: "reference", reference: "leave_types", required: true }, { name: "from_date", label: "From", kind: "date", required: true }, { name: "to_date", label: "To", kind: "date", required: true },
  { name: "is_half_day", label: "Half a day", kind: "boolean" }, { name: "reason", label: "Reason", kind: "long_text", required: true, max_length: 300 },
];
const dates = (r: Row) => (r.from_date === r.to_date ? date(r.from_date) : `${dayMonth(r.from_date)} to ${date(r.to_date)}`);

export default function Leave() {
  const { can } = useSession();
  const [{ status }, set] = useFilters({ status: "pending" });
  const query = useApi<Row[]>("/leave/requests", { status });
  const [adding, setAdding] = useState(false);
  const decide = useAction(({ id, approve }: Row) => api.post(`/leave/requests/${id}/decide`, { approve, note: "" }), { done: (_, v) => (v.approve ? "Leave approved" : "Leave declined") });
  const add = useAction((v: Row) => api.post("/leave", v), { done: "Leave recorded", onDone: () => setAdding(false), quiet: true });
  return (
    <Page title="Staff leave" actions={can("hr.write") && <Button icon={<Plus size={16} weight="bold" />} onClick={() => setAdding(true)}>Record leave for someone</Button>}>
      <Tabbed tabs={[
        { key: "requests", label: "Requests", content: () => (
          <>
            <Toolbar><Select aria-label="Status" className="!w-auto" choices={[["pending", "Waiting"], ["approved", "Approved"], ["rejected", "Declined"], ["cancelled", "Cancelled"]]} value={status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
            <DataTable label="Leave requests" rows={query.data} error={query.error} columns={[
              { key: "employee", label: "Name", render: (r) => <Person name={r.employee} detail={r.leave_type} /> }, { key: "dates", label: "Dates", render: dates }, { key: "days", label: "Days", num: true, render: (r) => count(r.days) }, { key: "reason", label: "Reason" },
              ...(status !== "pending" ? [{ key: "status", label: "Status", render: (r: Row) => <Status value={r.status} /> }] : []),
            ]} actions={can("hr.leave") && status === "pending" ? (r) => <span className="flex gap-1.5"><Button small look="primary" disabled={r.own} title={r.own ? "Someone else must approve your own leave" : undefined} onClick={() => decide.mutate({ id: r.id, approve: true })}>Approve</Button><Button small disabled={r.own} onClick={() => decide.mutate({ id: r.id, approve: false })}>Decline</Button></span> : undefined} empty={<Empty title={status === "pending" ? "No requests are waiting" : "Nothing here"} />} />
          </>
        ) },
        { key: "types", label: "Leave types", hidden: !can("hr.write"), content: () => <Register resource="leave_types" /> },
      ]} />
      <Drawer open={adding} onClose={() => setAdding(false)} title="Record leave"><Form fields={[{ name: "employee_id", label: "Who", kind: "reference", reference: "employees", required: true }, ...LEAVE]} submit="Record leave" onCancel={() => setAdding(false)} onSubmit={(v) => add.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

export function MyLeave() {
  const query = useApi("/leave/mine");
  const [asking, setAsking] = useState(false);
  const confirm = useConfirm();
  const ask = useAction((v: Row) => api.post("/leave", v), { done: "Request sent", onDone: () => setAsking(false), quiet: true });
  const cancel = useAction((id: string) => api.post(`/leave/${id}/cancel`), { done: "Request cancelled" });
  return (
    <Page title="My leave" actions={<Button look="primary" onClick={() => setAsking(true)}>Ask for leave</Button>}>
      <Load query={query}>
        {({ balances, requests }) => (
          <>
            <Sheet title="What you have left"><ul className="grid gap-x-10 gap-y-4 px-4 pb-5 sm:grid-cols-2 lg:grid-cols-3">{balances.map((b: Row) => <li key={b.leave_type_id}><div className="mb-1 flex justify-between"><span className="font-medium">{b.name}</span><span className="tabular-nums text-soft">{b.is_paid ? `${count(b.left)} of ${count(b.allowed)} days` : `${count(b.used)} days used`}</span></div>{b.allowed > 0 && <Meter label={`${b.name} used`} value={((b.used + b.pending) / b.allowed) * 100} />}</li>)}</ul></Sheet>
            <Sheet title="Your requests"><DataTable label="Your leave requests" rows={requests} columns={[{ key: "leave_type", label: "Leave" }, { key: "dates", label: "Dates", render: dates }, { key: "days", label: "Days", num: true, render: (r) => count(r.days) }, { key: "reason", label: "Reason", minor: true }, { key: "status", label: "Status", render: (r) => <Status value={r.status} /> }]} actions={(r) => (r.status === "pending" || (r.status === "approved" && r.from_date > today()) ? <Button small onClick={async () => (await confirm({ title: "Cancel this request?", action: "Cancel request", danger: true })) && cancel.mutate(r.id)}>Cancel</Button> : null)} empty={<Empty title="No requests yet" />} /></Sheet>
          </>
        )}
      </Load>
      <Drawer open={asking} onClose={() => setAsking(false)} title="Ask for leave"><Form fields={LEAVE} submit="Send request" onCancel={() => setAsking(false)} onSubmit={(v) => ask.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

// Payroll ---------------------------------------------------------------------------------------------------------

export function Payroll() {
  const { can } = useSession();
  const runs = useApi<Row[]>("/payroll");
  const [starting, setStarting] = useState(false);
  const [paying, setPaying] = useState<Row | null>(null);
  const confirm = useConfirm();
  const start = useAction((v: Row) => api.post<Row>("/payroll", v), { done: "Payroll calculated. Check it, then ask for approval.", onDone: () => setStarting(false), quiet: true });
  const act = useAction(({ id, ...v }: Row) => api.post(`/payroll/${id}/action`, v), { done: (_, v) => (v.action === "approve" ? "Payroll approved" : "Marked as paid. Payslips are now visible to staff."), onDone: () => setPaying(null), quiet: true });
  return (
    <Page title="Payroll" actions={can("payroll.process") && <Button look="primary" onClick={() => setStarting(true)}>Calculate a month</Button>}>
      <Notice>Amounts follow the pay components you set. PF, ESI, professional tax and income tax rules change often and vary by state, so have your accountant check them. Satrika doesn't file returns or pay salaries.</Notice>
      <Tabbed tabs={[
        { key: "runs", label: "Months", content: () => (
          <Load query={runs}>{(rows) => !rows.length ? <Empty title="No payroll yet">Set salaries first, then calculate a month. Unpaid leave is taken from attendance.</Empty> : (
            <ul className="divide-y divide-rule">{rows.map((r) => (
              <li key={r.id}><details>
                <summary className="flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 hover:bg-canvas">
                  <span className="min-w-36 flex-1 font-semibold">{monthYear(r.month)}</span><span className="text-soft">{plural(r.payslips, "payslip")}</span><span className="font-semibold tabular-nums">{money(r.net_paise)}</span><Status value={r.status} />
                  <span className="flex gap-2" onClick={(event) => event.preventDefault()}>
                    {r.status === "draft" && can("payroll.approve") && <Button small look="primary" disabled={r.own} title={r.own ? "Someone else must approve a payroll you calculated" : undefined} onClick={async () => (await confirm({ title: `Approve ${monthYear(r.month)}?`, body: `${money(r.net_paise)} to ${plural(r.payslips, "person", "people")}. It can't be recalculated after this.`, action: "Approve payroll" })) && act.mutate({ id: r.id, action: "approve" })}>Approve</Button>}
                    {r.status === "draft" && can("payroll.process") && <Button small onClick={() => start.mutate({ month: r.month })}>Recalculate</Button>}
                    {r.status === "approved" && can("payroll.process") && <Button small look="primary" onClick={() => setPaying(r)}>Mark as paid</Button>}
                    <IconButton small label="Download as Excel" icon={<DownloadSimple size={17} />} onClick={() => void openFile(`/payroll/${r.id}/export`)} />
                  </span>
                </summary>
                <Payslips run={r.id} />
              </details></li>
            ))}</ul>
          )}</Load>
        ) },
        { key: "salaries", label: "Salaries", content: () => <Salaries canWrite={can("payroll.process")} /> },
        { key: "components", label: "Pay components", hidden: !can("payroll.process"), content: () => <Register resource="salary_components" /> },
      ]} />
      <Modal open={starting} onClose={() => setStarting(false)} title="Calculate payroll"><Form fields={[{ name: "month", label: "Month", kind: "month", required: true, default: today().slice(0, 7) + "-01" }]} submit="Calculate" onCancel={() => setStarting(false)} onSubmit={(v) => start.mutateAsync(v)}><p className="text-soft">Mark staff attendance for the whole month first. Days without pay are worked out from it.</p></Form></Modal>
      <Modal open={paying !== null} onClose={() => setPaying(null)} title={`${paying ? monthYear(paying.month) : ""} has been paid`}><Form fields={[{ name: "paid_on", label: "Paid on", kind: "date", required: true, default: today(), max: today() }]} submit="Mark as paid" onCancel={() => setPaying(null)} onSubmit={(v) => act.mutateAsync({ id: paying?.id, action: "pay", ...v })}><p className="text-soft">This records a payment you made through your bank. No money moves from Satrika.</p></Form></Modal>
    </Page>
  );
}

function Payslips({ run }: { run: string }) {
  const query = useApi<Row[]>(`/payroll/${run}/payslips`);
  return <div className="border-t border-rule bg-canvas"><PayslipTable query={query} withName /></div>;
}

function PayslipTable({ query, withName }: { query: { data?: Row[]; error: any }; withName?: boolean }) {
  return <DataTable label="Payslips" rows={query.data} error={query.error} columns={[
    withName ? { key: "employee", label: "Name", render: (p) => <Person name={p.employee} detail={`${p.employee_no}, ${p.designation}`} /> } : { key: "month", label: "Month", render: (p) => monthYear(p.month) },
    { key: "unpaid_days", label: "Unpaid days", num: true, minor: true, render: (p) => count(p.unpaid_days) }, { key: "gross_paise", label: "Earned", num: true, render: (p) => money(p.gross_paise) }, { key: "deduction_paise", label: "Deducted", num: true, render: (p) => money(p.deduction_paise) }, { key: "net_paise", label: "Take-home", num: true, render: (p) => <span className="font-semibold">{money(p.net_paise)}</span> },
  ]} actions={(p) => <IconButton small label="Open payslip" icon={<Printer size={17} />} onClick={() => void openFile(`/payslips/${p.id}/pdf`)} />} empty={<Empty title="No payslips yet">They appear here once a month has been paid.</Empty>} />;
}

export function MyPayslips() {
  const query = useApi<Row[]>("/payslips/mine");
  return <Page title="My payslips"><Sheet><PayslipTable query={query} /></Sheet></Page>;
}

function Salaries({ canWrite }: { canWrite: boolean }) {
  const query = useApi<Row[]>("/salaries");
  const [editing, setEditing] = useState<Row | null>(null);
  const total = (query.data ?? []).reduce((sum, s) => sum + (s.gross_paise ?? 0), 0);
  return (
    <>
      {query.data && <Figures items={[{ label: "Monthly pay bill", value: moneyShort(total) }, { label: "Without a salary", value: count(query.data.filter((s) => !s.gross_paise).length) }]} />}
      <DataTable label="Salaries" rows={query.data} error={query.error} keyOf={(s) => s.employee_id} onRow={canWrite ? setEditing : undefined} columns={[
        { key: "name", label: "Name", render: (s) => <Person name={s.name} detail={s.designation} /> }, { key: "effective_from", label: "Since", render: (s) => date(s.effective_from) }, { key: "gross_paise", label: "Gross", num: true, render: (s) => (s.gross_paise ? money(s.gross_paise) : <span className="font-medium text-bad">Not set</span>) }, { key: "net_paise", label: "Take-home", num: true, render: (s) => (s.net_paise ? money(s.net_paise) : "–") },
      ]} actions={canWrite ? (s) => <Menu label={`Actions for ${s.name}`} items={[{ label: s.gross_paise ? "Revise salary" : "Set salary", onSelect: () => setEditing(s) }]} /> : undefined} />
      <Drawer open={editing !== null} onClose={() => setEditing(null)} title={editing ? `Salary of ${editing.name}` : ""}>{editing && <SalaryEditor person={editing} onDone={() => setEditing(null)} />}</Drawer>
    </>
  );
}

function SalaryEditor({ person, onDone }: { person: Row; onDone: () => void }) {
  const parts = useApi<Paged>("/salary-components", { page_size: 100 });
  const [from, setFrom] = useState(today().slice(0, 8) + "01");
  const [rows, setRows] = useState<{ component_id: string; value: string }[]>(() => (person.lines ?? []).map((l: Row) => ({ component_id: l.component_id, value: String(l.method === "fixed" ? l.amount_paise / 100 : l.percent) })));
  const component = (id: string) => parts.data?.items.find((p) => p.id === id);
  const fixed = (id: string) => component(id)?.method === "fixed";
  const save = useAction(() => api.post(`/salaries/${person.employee_id}`, { effective_from: from, note: "", lines: rows.map((r) => (fixed(r.component_id) ? { component_id: r.component_id, amount_paise: Math.round(Number(r.value) * 100), percent: 0 } : { component_id: r.component_id, amount_paise: 0, percent: Number(r.value) })) }), { done: "Salary saved", onDone });
  const set = (i: number, change: Partial<{ component_id: string; value: string }>) => setRows(rows.map((r, n) => (n === i ? { ...r, ...change } : r)));
  const bad = !rows.length || rows.some((r) => !r.component_id || r.value === "" || Number.isNaN(Number(r.value)) || Number(r.value) < 0);
  return (
    <div className="space-y-4 px-5 pb-6">
      <label className="block"><span className="mb-1 block font-medium">From</span><Input type="date" className="!w-auto" value={from} onChange={(event) => setFrom(event.target.value)} /><span className="mt-1 block text-xs text-soft">Earlier payslips don't change.</span></label>
      <ul className="space-y-2">{rows.map((r, i) => (
        <li key={i} className="flex items-center gap-2"><Select aria-label="Component" empty="Component" choices={parts.data?.items.map((p) => [p.id, p.name]) ?? []} value={r.component_id} onChange={(event) => set(i, { component_id: event.target.value })} /><Input aria-label="Value" inputMode="decimal" className="!w-28 text-right tabular-nums" value={r.value} onChange={(event) => set(i, { value: event.target.value })} /><span className="w-16 flex-none text-xs text-soft">{r.component_id ? (fixed(r.component_id) ? "₹ a month" : "% of basic") : ""}</span><IconButton label="Remove" icon={<X size={15} />} onClick={() => setRows(rows.filter((_, n) => n !== i))} /></li>
      ))}</ul>
      <Button small look="quiet" icon={<Plus size={13} weight="bold" />} onClick={() => setRows([...rows, { component_id: "", value: "" }])}>Add a component</Button>
      <div className="flex justify-end gap-2"><Button onClick={onDone}>Cancel</Button><Button look="primary" disabled={bad} busy={save.isPending} onClick={() => save.mutate()}>Save salary</Button></div>
    </div>
  );
}

