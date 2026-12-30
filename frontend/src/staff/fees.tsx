import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { type Paged, type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { addDays, date, money, moneyShort, payMode, percent, plural, today, toPaise } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Figures, IconButton, Load, Notice, Pager, Person, Status, Tag, TextLink, cx } from "../ui/basic";
import { Bars, TimeChart } from "../ui/charts";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Field, Form, Input, SearchBox, Select, Textarea, Tick } from "../ui/form";
import { DownloadSimple, Plus, Printer, X } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { FindAccount } from "./home";
import { ClassSelect, useStructure } from "./pickers";
import { Register } from "./register";

export const MODES: [string, string][] = [["upi", "UPI"], ["cash", "Cash"], ["bank_transfer", "Bank transfer"], ["cheque", "Cheque"], ["card", "Card"], ["demand_draft", "Demand draft"]];

export default function Fees() {
  const { can } = useSession();
  const summary = useApi("/fees/summary");
  const approvals = useApi(can("fees.approve") ? "/fees/approvals" : null);
  const waiting = (approvals.data?.refunds.length ?? 0) + (approvals.data?.concessions.length ?? 0);
  return (
    <Page title="Fees">
      <Sheet title={can("fees.collect") ? "Collect a fee" : "Fee accounts"}><FindAccount /></Sheet>
      <Sheet title="This year so far">
        <Load query={summary} rows={2}>{(s) => <Figures items={[
          { label: "Billed", value: moneyShort(s.billed_paise) }, { label: "Collected", value: moneyShort(s.collected_paise), detail: s.billed_paise ? percent(Math.round((s.collected_paise / s.billed_paise) * 100)) : undefined },
          { label: "Not yet paid", value: moneyShort(s.outstanding_paise) }, { label: "Overdue", value: <span className={cx(s.overdue_paise > 0 && "text-bad")}>{moneyShort(s.overdue_paise)}</span>, detail: plural(s.overdue_students, "student"), to: "/app/fees?tab=dues" },
          { label: "Concessions", value: moneyShort(s.concession_paise) }, { label: "Received today", value: money(s.today_paise) },
        ]} />}</Load>
      </Sheet>
      <Tabbed tabs={[
        { key: "dues", label: "Who owes", content: () => <Dues /> },
        { key: "collection", label: "Collection", content: () => <Collection /> },
        { key: "structures", label: "Fee structures", hidden: !can("fees.configure"), content: () => <Structures /> },
        { key: "approvals", label: "Approvals", count: waiting, hidden: !can("fees.approve"), content: () => <Approvals /> },
        { key: "heads", label: "Fee heads", hidden: !can("fees.configure"), content: () => <Register resource="fee_heads" /> },
        { key: "concessions", label: "Concession types", hidden: !can("fees.configure"), content: () => <Register resource="concession_types" /> },
      ]} />
    </Page>
  );
}

function Dues() {
  const { can } = useSession();
  const [filters, set] = useFilters({ q: "", class_id: "", overdue: "true", page: "1" });
  const list = useApi<Paged>("/fees/dues", filters, { keep: true });
  const [picked, setPicked] = useState<string[]>([]);
  const remind = useAction((ids: string[]) => api.post<Row>("/fees/remind", { student_ids: ids }), { done: (r) => (r.messages ? `${plural(r.messages, "reminder")} sent` : "None of these families use Satrika yet, so nobody was reminded"), onDone: () => setPicked([]) });
  const rows = list.data?.items ?? [];
  const all = rows.length > 0 && rows.every((r) => picked.includes(r.id));
  return (
    <>
      <Toolbar>
        <SearchBox className="min-w-48 flex-1 sm:max-w-xs" label="Student or admission no." value={filters.q} onChange={(q) => set({ q })} />
        <ClassSelect value={filters.class_id} onChange={(class_id) => set({ class_id })} />
        <Select aria-label="Which dues" className="!w-auto" choices={[["true", "Overdue only"], ["false", "Everything due"]]} value={filters.overdue} onChange={(event) => set({ overdue: event.target.value })} />
        <span className="ml-auto flex items-center gap-2">
          {can("fees.collect") && picked.length > 0 && <Button look="primary" busy={remind.isPending} onClick={() => remind.mutate(picked)}>Remind {plural(picked.length, "family", "families")}</Button>}
          <IconButton label="Download as Excel" icon={<DownloadSimple size={19} />} onClick={() => void openFile("/fees/dues/export", { class_id: filters.class_id, overdue: filters.overdue })} />
        </span>
      </Toolbar>
      {rows.length > 0 && <div className="border-b border-rule px-4 py-1.5"><Tick label="Select everyone on this page" checked={all} onChange={() => setPicked(all ? picked.filter((id) => !rows.some((r) => r.id === id)) : [...new Set([...picked, ...rows.map((r) => r.id)])])} /></div>}
      <DataTable
        label="Students who owe fees" rows={list.data?.items} error={list.error} to={(r) => `/app/fees/students/${r.id}`}
        columns={[
          { key: "full_name", label: "Student", render: (r) => <span className="flex items-center gap-3"><input type="checkbox" className="tick" aria-label={`Select ${r.full_name}`} checked={picked.includes(r.id)} onClick={(event) => event.stopPropagation()} onChange={(event) => setPicked(event.target.checked ? [...picked, r.id] : picked.filter((id) => id !== r.id))} /><Person name={r.full_name} detail={`${r.section}, ${r.admission_no}`} /></span> },
          { key: "due_paise", label: "Amount", num: true, render: (r) => <span className="font-semibold">{money(r.due_paise)}</span> }, { key: "invoices", label: "Invoices", num: true, minor: true },
          { key: "days", label: "Oldest", render: (r) => (r.days > 0 ? <span className={cx(r.days > 60 && "font-medium text-bad")}>{plural(r.days, "day")} late</span> : `Due ${date(r.oldest)}`) },
        ]}
        empty={<Empty title={filters.q || filters.class_id ? "Nobody matches" : "Nothing is overdue"} />}
      />
      {list.data && list.data.total > 0 && <Pager page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={(page) => set({ page: String(page) })} noun="student" />}
    </>
  );
}

function Collection() {
  const [range, set] = useFilters({ start: addDays(today(), -29), end: today() });
  const query = useApi("/fees/collection", range, { keep: true });
  return (
    <>
      <Toolbar><DateRange {...range} onChange={set} /></Toolbar>
      <Load query={query}>
        {(d) => (
          <div className="space-y-5 py-4">
            <p className="px-4 text-xl font-semibold">{money(d.total_paise)} <span className="text-sm font-normal text-soft">received from {date(d.start)} to {date(d.end)}</span></p>
            <TimeChart label="Fees received each day" shape="column" data={d.by_day.map((r: Row) => ({ x: r.date, amount: r.amount_paise }))} series={[{ key: "amount", label: "Received" }]} format={money} axis={moneyShort} />
            <div className="grid gap-x-8 gap-y-4 md:grid-cols-3">
              <div><h3 className="px-4 pb-2">How it was paid</h3><Bars label="By payment mode" format={money} rows={d.by_mode.map((r: Row) => ({ label: payMode(r.mode), value: r.amount_paise, note: String(r.count) }))} /></div>
              <div><h3 className="px-4 pb-2">What it was for</h3><Bars label="By fee head" format={money} rows={d.by_head.map((r: Row) => ({ label: r.head, value: r.amount_paise }))} /></div>
              <div><h3 className="px-4 pb-2">By class</h3><Bars label="By class" format={money} rows={d.by_class.map((r: Row) => ({ label: r.class, value: r.amount_paise }))} /></div>
            </div>
          </div>
        )}
      </Load>
    </>
  );
}

export function DateRange({ start, end, onChange }: { start: string; end: string; onChange: (change: { start?: string; end?: string }) => void }) {
  return <span className="flex flex-wrap items-center gap-2"><input type="date" aria-label="From" className="control !w-auto" value={start} max={end} onChange={(event) => onChange({ start: event.target.value })} /> to <input type="date" aria-label="To" className="control !w-auto" value={end} min={start} onChange={(event) => onChange({ end: event.target.value })} /></span>;
}

// Structures ------------------------------------------------------------------------------------------------------

function Structures() {
  const query = useApi<Row[]>("/fees/structures");
  const classes = useStructure();
  const [editing, setEditing] = useState<Row | null>(null);
  const confirm = useConfirm();
  const act = useAction(({ id, verb }: { id: string; verb: string }) => api.post<Row>(`/fees/structures/${id}/${verb}`), { done: (r, v) => (v.verb === "issue" ? `${plural(r.issued ?? 0, "invoice")} issued` : v.verb === "activate" ? "Structure is active" : "Structure archived") });
  const names = (ids: string[]) => (ids.length ? classes.filter((c) => ids.includes(c.id)).map((c) => c.name).join(", ") : "Every class");
  const copy = (s: Row): Row => ({ name: `${s.name} (copy)`, class_ids: s.class_ids, instalments: s.instalments });
  return (
    <>
      <Toolbar><span className="ml-auto"><Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setEditing({ name: "", class_ids: [], instalments: [{ name: "", due_on: today(), items: [] }] })}>New structure</Button></span></Toolbar>
      <Load query={query}>
        {(rows) => !rows.length ? <Empty title="No fee structures yet">A structure says what each class pays and when. Invoices are issued from it.</Empty> : (
          <ul className="divide-y divide-rule">
            {rows.map((s) => (
              <li key={s.id} className="px-4 py-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div><h3 className="flex items-center gap-2">{s.name} <Status value={s.status} /></h3><p className="text-soft">{names(s.class_ids)}. {money(s.total_paise)} a year. {s.invoices ? `${plural(s.invoices, "invoice")} issued` : "No invoices yet"}</p></div>
                  <span className="flex gap-2">
                    {s.status === "draft" && <Button small look="primary" onClick={() => act.mutate({ id: s.id, verb: "activate" })}>Activate</Button>}
                    {s.status === "active" && <Button small onClick={async () => (await confirm({ title: `Issue invoices from ${s.name}?`, body: "Every student in these classes gets one invoice for each instalment. Students who already have them are skipped.", action: "Issue invoices" })) && act.mutate({ id: s.id, verb: "issue" })}>Issue invoices</Button>}
                    <Menu label={`Actions for ${s.name}`} items={[!s.invoices && { label: "Edit", onSelect: () => setEditing(s) }, { label: "Copy", onSelect: () => setEditing(copy(s)) }, s.status === "active" && { label: "Archive", onSelect: () => act.mutate({ id: s.id, verb: "archive" }) }]} />
                  </span>
                </div>
                <div className="mt-2 grid gap-x-8 gap-y-1 sm:grid-cols-2 lg:grid-cols-4">{s.instalments.map((i: Row) => <p key={i.id}><span className="font-medium">{i.name}</span><span className="block text-soft">{money(i.total_paise)}, due {date(i.due_on)}</span></p>)}</div>
              </li>
            ))}
          </ul>
        )}
      </Load>
      <Drawer wide open={editing !== null} onClose={() => setEditing(null)} title={editing?.id ? `Edit ${editing.name}` : "New fee structure"}>{editing && <StructureEditor value={editing} onDone={() => setEditing(null)} />}</Drawer>
    </>
  );
}

function StructureEditor({ value, onDone }: { value: Row; onDone: () => void }) {
  const classes = useStructure();
  const heads = useApi<Paged>("/fees/heads", { page_size: 100 }).data?.items.filter((h) => h.category !== "late_fee") ?? [];
  const [name, setName] = useState<string>(value.name);
  const [chosen, setChosen] = useState<string[]>(value.class_ids);
  const [rows, setRows] = useState<Row[]>(() => value.instalments.map((i: Row) => ({ name: i.name, due_on: i.due_on, items: i.items.map((x: Row) => ({ head_id: x.head_id, amount: String(x.amount_paise / 100) })) })));
  const save = useAction((body: Row) => (value.id ? api.put(`/fees/structures/${value.id}`, body) : api.post("/fees/structures", body)), { done: "Fee structure saved", onDone });
  const patch = (i: number, change: Row) => setRows(rows.map((r, n) => (n === i ? { ...r, ...change } : r)));
  const total = (r: Row) => r.items.reduce((sum: number, x: Row) => sum + (toPaise(x.amount) ?? 0), 0);
  const bad = !name.trim() || rows.some((r) => !r.name.trim() || !r.due_on || !r.items.length || r.items.some((x: Row) => !x.head_id || !toPaise(x.amount)));
  return (
    <div className="space-y-5 px-5 pb-24">
      <label className="block"><span className="mb-1 block font-medium">Name</span><Input value={name} onChange={(event) => setName(event.target.value)} placeholder="Classes 1 to 5" /></label>
      <fieldset><legend className="mb-1 font-medium">Classes</legend><div className="flex flex-wrap gap-x-5">{classes.map((c) => <Tick key={c.id} label={c.name} checked={chosen.includes(c.id)} onChange={(event) => setChosen(event.target.checked ? [...chosen, c.id] : chosen.filter((x) => x !== c.id))} />)}</div></fieldset>
      {rows.map((r, i) => (
        <fieldset key={i} className="border-t border-line pt-3">
          <div className="flex flex-wrap items-end gap-3">
            <label className="min-w-40 flex-1"><span className="mb-1 block font-medium">Instalment {i + 1}</span><Input value={r.name} placeholder="April to June" onChange={(event) => patch(i, { name: event.target.value })} /></label>
            <label><span className="mb-1 block font-medium">Due on</span><Input type="date" value={r.due_on} onChange={(event) => patch(i, { due_on: event.target.value })} /></label>
            <p className="pb-2 font-semibold tabular-nums">{money(total(r))}</p>
            {rows.length > 1 && <IconButton label={`Remove instalment ${i + 1}`} icon={<X size={16} />} onClick={() => setRows(rows.filter((_, n) => n !== i))} />}
          </div>
          <ul className="mt-2 space-y-2">{r.items.map((x: Row, n: number) => (
            <li key={n} className="flex gap-2"><Select aria-label="Fee head" empty="Fee head" choices={heads.map((h) => [h.id, h.name])} value={x.head_id} onChange={(event) => patch(i, { items: r.items.map((y: Row, k: number) => (k === n ? { ...y, head_id: event.target.value } : y)) })} /><Input aria-label="Amount in rupees" inputMode="decimal" className="!w-36 text-right tabular-nums" placeholder="0" value={x.amount} onChange={(event) => patch(i, { items: r.items.map((y: Row, k: number) => (k === n ? { ...y, amount: event.target.value } : y)) })} /><IconButton label="Remove this head" icon={<X size={15} />} onClick={() => patch(i, { items: r.items.filter((_: Row, k: number) => k !== n) })} /></li>
          ))}</ul>
          <Button small look="quiet" className="mt-1" icon={<Plus size={13} weight="bold" />} onClick={() => patch(i, { items: [...r.items, { head_id: "", amount: "" }] })}>Add a fee head</Button>
        </fieldset>
      ))}
      <Button icon={<Plus size={14} weight="bold" />} onClick={() => setRows([...rows, { name: "", due_on: rows.at(-1)?.due_on ?? today(), items: structuredClone(rows.at(-1)?.items ?? []) }])}>Add an instalment</Button>
      <div className="fixed right-0 bottom-0 flex w-full items-center justify-end gap-3 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><span className="mr-auto font-semibold">{money(rows.reduce((sum, r) => sum + total(r), 0))} a year</span><Button onClick={onDone}>Cancel</Button><Button look="primary" disabled={bad} busy={save.isPending} onClick={() => save.mutate({ name, class_ids: chosen, instalments: rows.map((r) => ({ name: r.name, due_on: r.due_on, items: r.items.map((x: Row) => ({ head_id: x.head_id, amount_paise: toPaise(x.amount) })) })) })}>Save structure</Button></div>
    </div>
  );
}

export function Approvals() {
  const query = useApi("/fees/approvals");
  const [refund, setRefund] = useState<Row | null>(null);
  const concession = useAction(({ id, approve }: Row) => api.post(`/fees/concessions/${id}/decide`, { approve, reference: "" }), { done: (_, v) => (v.approve ? "Concession approved" : "Concession declined") });
  const decide = useAction(({ id, ...values }: Row) => api.post(`/fees/refunds/${id}/decide`, values), { done: (_, v) => (v.approve ? "Refund approved" : "Refund declined"), onDone: () => setRefund(null), quiet: true });
  return (
    <Load query={query}>
      {({ refunds, concessions }) => !refunds.length && !concessions.length ? <Empty title="Nothing is waiting for approval" /> : (
        <>
          {concessions.length > 0 && <DataTable label="Concessions" rows={concessions} columns={[{ key: "student", label: "Concession", render: (c) => <Person name={c.student} detail={`${c.concession}, ${c.method === "percent" ? percent(c.percent) : money(c.type_amount_paise)} off`} /> }, { key: "reason", label: "Reason" }]} actions={(c) => <span className="flex gap-1.5"><Button small look="primary" disabled={c.own} title={c.own ? "Someone else must approve this" : undefined} onClick={() => concession.mutate({ id: c.id, approve: true })}>Approve</Button><Button small disabled={c.own} onClick={() => concession.mutate({ id: c.id, approve: false })}>Decline</Button></span>} />}
          {refunds.length > 0 && <DataTable label="Refunds" rows={refunds} columns={[{ key: "student", label: "Refund", render: (r) => <Person name={r.student} detail={r.receipt && `Receipt ${r.receipt}`} /> }, { key: "amount_paise", label: "Amount", num: true, render: (r) => money(r.amount_paise) }, { key: "reason", label: "Reason" }]} actions={(r) => <span className="flex gap-1.5"><Button small look="primary" disabled={r.own} title={r.own ? "Someone else must approve this" : undefined} onClick={() => setRefund(r)}>Approve</Button><Button small disabled={r.own} onClick={() => decide.mutate({ id: r.id, approve: false, reference: "" })}>Decline</Button></span>} />}
          <Modal open={refund !== null} onClose={() => setRefund(null)} title={`Refund ${money(refund?.amount_paise)}`}><Form fields={[{ name: "reference", label: "Transfer or voucher number", required: true, help: "Record the refund you have made outside Satrika." }]} submit="Approve refund" onCancel={() => setRefund(null)} onSubmit={(v) => decide.mutateAsync({ id: refund?.id, approve: true, ...v })} /></Modal>
        </>
      )}
    </Load>
  );
}

export const ApprovalsPage = () => <Page title="Fee approvals" back={{ to: "/app/fees", label: "Fees" }}><Sheet><Approvals /></Sheet></Page>;

// One student's account ------------------------------------------------------------------------------------------------

export function FeeAccount() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const query = useApi(`/fees/students/${id}`);
  const [open, setOpen] = useState<"concession" | null>(null);
  const [refund, setRefund] = useState<Row | null>(null);
  const [bounce, setBounce] = useState<Row | null>(null);
  const [cancel, setCancel] = useState<Row | null>(null);
  const [receipt, setReceipt] = useState<Row | null>(null);
  const close = () => { setOpen(null); setRefund(null); setBounce(null); setCancel(null); };
  const concession = useAction((v: Row) => api.post("/fees/concessions", { ...v, student_id: id }), { done: "Sent for approval", onDone: close, quiet: true });
  const askRefund = useAction((v: Row) => api.post(`/fees/payments/${refund?.id}/refund`, v), { done: "Refund sent for approval", onDone: close, quiet: true });
  const bounced = useAction((v: Row) => api.post(`/fees/payments/${bounce?.id}/bounce`, v), { done: "Payment marked as bounced. The invoices are due again.", onDone: close, quiet: true });
  const cancelled = useAction((v: Row) => api.post(`/fees/invoices/${cancel?.id}/cancel`, v), { done: "Invoice cancelled", onDone: close, quiet: true });
  return (
    <Load query={query} rows={8}>
      {(a) => (
        <Page
          title={a.student.name} back={{ to: "/app/fees", label: "Fees" }} intro={<>{a.student.section}, {a.student.admission_no}. <TextLink to={`/app/students/${id}`}>Student record</TextLink></>}
          actions={can("fees.collect") && <Button onClick={() => setOpen("concession")}>Ask for a concession</Button>}
          aside={can("fees.collect") && a.due_paise > 0 ? <CollectPanel account={a} studentId={id} onDone={setReceipt} /> : undefined}
        >
          {receipt && <Notice tone="good" title={`Receipt ${receipt.number} for ${money(receipt.snapshot.amount_paise)}`} action={<Button small look="primary" icon={<Printer size={15} />} onClick={() => void openFile(`/fees/receipts/${receipt.id}/pdf`)}>Print receipt</Button>} />}
          <Sheet>
            <Figures items={[{ label: "Due now", value: money(a.due_paise) }, { label: "Overdue", value: <span className={cx(a.overdue_paise > 0 && "text-bad")}>{money(a.overdue_paise)}</span> }, ...(a.balance_paise < 0 ? [{ label: "Credit", value: money(-a.balance_paise) }] : [])]} />
            {a.concessions.length > 0 && <p className="flex flex-wrap gap-2 px-4 pb-4">{a.concessions.map((c: Row) => <Tag key={c.id} tone={c.status === "approved" ? "good" : "warn"}>{c.name}{c.status !== "approved" && `, ${c.status}`}</Tag>)}</p>}
          </Sheet>
          <Tabbed tabs={[
            { key: "invoices", label: "Invoices", content: () => (
              <DataTable label="Invoices" rows={a.invoices} columns={[
                { key: "title", label: "Invoice", render: (i) => <span>{i.title}<span className="block text-xs text-soft">{i.number}. {i.lines.map((l: Row) => l.description).join(", ")}</span></span> }, { key: "due_on", label: "Due", render: (i) => date(i.due_on) },
                { key: "total_paise", label: "Amount", num: true, render: (i) => <span>{money(i.total_paise)}{i.concession_paise > 0 && <span className="block text-xs text-soft">{money(i.concession_paise)} off</span>}</span> }, { key: "balance_paise", label: "Left to pay", num: true, render: (i) => (i.status === "cancelled" ? "–" : money(i.balance_paise)) },
                { key: "status", label: "Status", render: (i) => <Status value={i.is_overdue ? "overdue" : i.status === "open" ? "due" : i.status} /> },
              ]} actions={can("fees.approve") ? (i) => (i.status === "open" ? <Menu label={`Actions for ${i.number}`} items={[{ label: "Cancel invoice", danger: true, onSelect: () => setCancel(i) }]} /> : null) : undefined} empty="No invoices yet" />
            ) },
            { key: "payments", label: "Payments", content: () => (
              <DataTable label="Payments" rows={a.payments} columns={[
                { key: "receipt", label: "Receipt", render: (p) => <span>{p.receipt}{p.is_simulated && <Tag tone="note">Simulated</Tag>}</span> }, { key: "received_on", label: "Date", render: (p) => date(p.received_on) }, { key: "mode", label: "Mode", render: (p) => <span>{payMode(p.mode)}{p.reference && <span className="block text-xs text-soft">{p.reference}</span>}</span> },
                { key: "amount_paise", label: "Amount", num: true, render: (p) => <span>{money(p.amount_paise)}{p.refunded_paise > 0 && <span className="block text-xs text-soft">{money(p.refunded_paise)} refunded</span>}</span> }, { key: "status", label: "Status", render: (p) => <Status value={p.status} /> },
              ]} actions={(p) => <Menu label={`Actions for ${p.receipt}`} items={[{ label: "Open receipt", icon: <Printer size={17} />, onSelect: () => void openFile(`/fees/receipts/${p.receipt_id}/pdf`) }, can("fees.refund") && p.status === "received" && p.refunded_paise < p.amount_paise && { label: "Ask for a refund", onSelect: () => setRefund(p) }, can("fees.collect") && p.status === "received" && ["cheque", "demand_draft"].includes(p.mode) && { label: "Mark as bounced", danger: true, onSelect: () => setBounce(p) }]} />} empty="No payments yet" />
            ) },
            { key: "ledger", label: "Ledger", content: () => (
              <DataTable label="Ledger" rows={a.ledger} columns={[{ key: "entry_on", label: "Date", render: (l) => date(l.entry_on) }, { key: "description", label: "Entry" }, { key: "debit_paise", label: "Charged", num: true, render: (l) => (l.debit_paise ? money(l.debit_paise) : "") }, { key: "credit_paise", label: "Received", num: true, render: (l) => (l.credit_paise ? money(l.credit_paise) : "") }, { key: "balance_paise", label: "Balance", num: true, render: (l) => money(l.balance_paise) }]} empty="No entries yet" />
            ) },
          ]} />
          <Drawer open={open === "concession"} onClose={close} title="Ask for a concession"><Form fields={[{ name: "concession_type_id", label: "Concession", kind: "reference", reference: "concession_types", required: true }, { name: "reason", label: "Reason", kind: "long_text", required: true, max_length: 300 }]} submit="Send for approval" onCancel={close} onSubmit={(v) => concession.mutateAsync(v)}><p className="text-soft">Someone else must approve it. Unpaid invoices are then reduced.</p></Form></Drawer>
          <Modal open={refund !== null} onClose={close} title={`Refund from ${refund?.receipt}`}>{refund && <Form fields={[{ name: "amount_paise", label: "Amount", kind: "money", required: true, default: refund.amount_paise - refund.refunded_paise }, { name: "mode", label: "How it is returned", kind: "choice", required: true, choices: MODES, default: "bank_transfer" }, { name: "reason", label: "Reason", kind: "long_text", required: true, max_length: 300 }]} submit="Send for approval" onCancel={close} onSubmit={(v) => askRefund.mutateAsync(v)} />}</Modal>
          <Modal open={bounce !== null} onClose={close} title={`${bounce?.receipt} bounced`}><Form danger fields={[{ name: "reason", label: "Reason from the bank", required: true, max_length: 200 }]} submit="Mark as bounced" onCancel={close} onSubmit={(v) => bounced.mutateAsync(v)} /></Modal>
          <Modal open={cancel !== null} onClose={close} title={`Cancel ${cancel?.number}`}><Form danger fields={[{ name: "reason", label: "Reason", required: true, max_length: 200 }]} submit="Cancel invoice" onCancel={close} onSubmit={(v) => cancelled.mutateAsync(v)} /></Modal>
        </Page>
      )}
    </Load>
  );
}

/** Choose what is being paid; the amount follows. A repeated click can't create a second receipt. */
function CollectPanel({ account, studentId, onDone }: { account: Row; studentId: string; onDone: (receipt: Row) => void }) {
  const open: Row[] = account.invoices.filter((i: Row) => i.balance_paise > 0 && i.status !== "cancelled").sort((a: Row, b: Row) => a.due_on.localeCompare(b.due_on));
  const [picked, setPicked] = useState<string[]>(() => { const late = open.filter((i) => i.is_overdue); return (late.length ? late : open.slice(0, 1)).map((i) => i.id); });
  const due = open.filter((i) => picked.includes(i.id)).reduce((sum, i) => sum + i.balance_paise, 0);
  const [typed, setTyped] = useState<string | null>(null);
  const [how, setHow] = useState("upi");
  const [reference, setReference] = useState("");
  const [on, setOn] = useState(today());
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  // The same key is sent again on a retry, so the server returns the first receipt instead of making another.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const amount = typed === null ? due : toPaise(typed);
  const collect = useAction(() => api.post<Row>("/fees/collect", { student_id: studentId, amount_paise: amount, mode: how, reference, received_on: on, invoice_ids: picked, note, idempotency_key: key }), {
    done: "Payment recorded", quiet: true, onDone: (r) => { onDone(r); setKey(crypto.randomUUID()); setTyped(null); setReference(""); setNote(""); setPicked([]); window.scrollTo({ top: 0, behavior: "smooth" }); },
  });
  const submit = async () => {
    const found: Record<string, string> = {};
    if (!amount) found.amount_paise = "Enter an amount in rupees.";
    if (how !== "cash" && !reference.trim()) found.reference = "Enter the transaction or cheque number.";
    setErrors(found);
    if (!Object.keys(found).length) await collect.mutateAsync().catch((error) => setErrors(error.fields ?? {}));
  };
  return (
    <Sheet title="Collect a payment">
      <form noValidate onSubmit={(event) => { event.preventDefault(); void submit(); }} className="space-y-4 px-4 pb-4">
        <fieldset><legend className="mb-1 font-medium">For</legend><ul className="divide-y divide-rule">{open.map((i) => <li key={i.id}><label className="flex items-start gap-2.5 py-2"><input type="checkbox" className="tick mt-0.5" checked={picked.includes(i.id)} onChange={(event) => { setTyped(null); setPicked(event.target.checked ? [...picked, i.id] : picked.filter((x) => x !== i.id)); }} /><span className="min-w-0 flex-1">{i.title}<span className={cx("block text-xs", i.is_overdue ? "font-medium text-bad" : "text-soft")}>{i.is_overdue ? "Was due" : "Due"} {date(i.due_on)}</span></span><span className="tabular-nums">{money(i.balance_paise)}</span></label></li>)}</ul></fieldset>
        <Field label="Amount" error={errors.amount_paise}>{(ids) => <div className="relative"><span aria-hidden className="absolute top-1/2 left-3 -translate-y-1/2 text-lg text-soft">₹</span><Input {...ids} inputMode="decimal" className="!min-h-12 !pl-8 text-xl font-semibold tabular-nums" value={typed ?? String(due / 100)} onChange={(event) => setTyped(event.target.value)} /></div>}</Field>
        <fieldset><legend className="mb-1 font-medium">Paid by</legend><div className="grid grid-cols-3 gap-1.5">{MODES.slice(0, 5).map(([value, label]) => <button key={value} type="button" aria-pressed={how === value} onClick={() => setHow(value)} className={cx("min-h-10 rounded-md border px-2 font-medium", how === value ? "border-brand bg-brand-wash text-brand" : "border-line hover:bg-canvas")}>{label}</button>)}</div></fieldset>
        {how !== "cash" && <Field label={how === "cheque" ? "Cheque number" : "Transaction number"} error={errors.reference}>{(ids) => <Input {...ids} value={reference} onChange={(event) => setReference(event.target.value)} />}</Field>}
        <Field label="Received on" error={errors.received_on}>{(ids) => <Input {...ids} type="date" max={today()} value={on} onChange={(event) => setOn(event.target.value)} />}</Field>
        <Field label="Note" required={false}>{(ids) => <Textarea {...ids} className="!min-h-14" rows={2} value={note} onChange={(event) => setNote(event.target.value)} />}</Field>
        <Button type="submit" look="primary" className="w-full !min-h-11" busy={collect.isPending} disabled={!picked.length}>Record {amount ? money(amount) : "payment"}</Button>
      </form>
    </Sheet>
  );
}

export function Receipts() {
  const [filters, set] = useFilters({ q: "", mode: "", start: "", end: "", page: "1" });
  const list = useApi<Paged>("/fees/receipts", filters, { keep: true });
  const navigate = useNavigate();
  return (
    <Page title="Receipts">
      <Sheet>
        <Toolbar>
          <SearchBox className="min-w-48 flex-1 sm:max-w-xs" label="Receipt, student or reference" value={filters.q} onChange={(q) => set({ q })} />
          <Select aria-label="Mode" className="!w-auto" empty="Any mode" choices={[...MODES, ["online", "Online"]]} value={filters.mode} onChange={(event) => set({ mode: event.target.value })} />
          <DateRange start={filters.start} end={filters.end} onChange={set} />
        </Toolbar>
        <DataTable
          label="Receipts" rows={list.data?.items} error={list.error} onRow={(r) => navigate(`/app/fees/students/${r.student_id}?tab=payments`)}
          columns={[{ key: "number", label: "Receipt", render: (r) => <span className="font-medium">{r.number} {r.is_simulated && <Tag tone="note">Simulated</Tag>}</span> }, { key: "student", label: "Student", render: (r) => <span>{r.student}<span className="block text-xs text-soft">{r.admission_no}</span></span> }, { key: "received_on", label: "Date", render: (r) => date(r.received_on) }, { key: "mode", label: "Mode", render: (r) => payMode(r.mode) }, { key: "reference", label: "Reference", minor: true }, { key: "amount_paise", label: "Amount", num: true, render: (r) => <span className="font-semibold">{money(r.amount_paise)}</span> }, { key: "status", label: "Status", minor: true, render: (r) => <Status value={r.status} /> }]}
          actions={(r) => <IconButton small label={`Print ${r.number}`} icon={<Printer size={17} />} onClick={() => void openFile(`/fees/receipts/${r.id}/pdf`)} />} empty={<Empty title="No receipts match" />}
        />
        {list.data && list.data.total > 0 && <Pager page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={(page) => set({ page: String(page) })} noun="receipt" />}
      </Sheet>
    </Page>
  );
}

