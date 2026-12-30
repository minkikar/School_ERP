import { useRef, useState } from "react";
import { type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, money, moneyShort, monthYear, plural, today } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Figures, Load, Notice, Status, Tag } from "../ui/basic";
import { Bars } from "../ui/charts";
import { Modal, useConfirm } from "../ui/feedback";
import { Form, Select } from "../ui/form";
import { UploadSimple } from "../ui/icons";
import { Page, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { DateRange } from "./fees";
import { Register } from "./register";

export default function Expenses() {
  const { can } = useSession();
  const { user } = useMe();
  const [paying, setPaying] = useState<Row | null>(null);
  const decide = useAction(({ id, ...values }: Row) => api.post(`/expenses/${id}/decide`, values), { done: (_, v) => (v.approve ? "Expense approved" : "Expense declined"), onDone: () => setPaying(null), quiet: true });
  return (
    <Page title="Expenses">
      <Tabbed tabs={[
        { key: "list", label: "Expenses", content: () => (
          <Register
            resource="expenses" columns={["payee", "category_id", "spent_on", "amount_paise", "status"]} hide={["status"]} intro={null}
            rowActions={(e) => (can("finance.approve") && e.status === "pending" ? (e.recorded_by === user.id ? [{ label: "Needs someone else's approval", onSelect: () => undefined }] : [{ label: "Approve", onSelect: () => setPaying(e) }, { label: "Decline", danger: true, onSelect: () => decide.mutate({ id: e.id, approve: false, reference: "" }) }]) : [])}
          />
        ) },
        { key: "summary", label: "Income and spending", content: () => <Summary /> },
        { key: "categories", label: "Categories", hidden: !can("finance.write"), content: () => <Register resource="expense_categories" /> },
      ]} />
      <Modal open={paying !== null} onClose={() => setPaying(null)} title={`Approve ${money(paying?.amount_paise)} to ${paying?.payee}`}><Form fields={[{ name: "reference", label: "Payment reference", help: "The bank or voucher number, if it has been paid." }]} submit="Approve expense" onCancel={() => setPaying(null)} onSubmit={(v) => decide.mutateAsync({ id: paying?.id, approve: true, ...v })} /></Modal>
    </Page>
  );
}

function Summary() {
  const { year } = useMe();
  const [range, set] = useFilters({ start: year?.starts_on ?? today(), end: today() });
  const query = useApi("/finance/summary", range, { keep: true });
  return (
    <>
      <Toolbar><DateRange {...range} onChange={set} /></Toolbar>
      <Load query={query}>
        {(d) => (
          <>
            <Figures items={[{ label: "Fees received", value: moneyShort(d.income_paise) }, { label: "Spent", value: moneyShort(d.expense_paise) }, { label: "Difference", value: moneyShort(d.income_paise - d.expense_paise) }, { label: "Waiting for approval", value: moneyShort(d.pending_paise) }]} />
            <div className="grid gap-x-8 gap-y-4 pb-3 md:grid-cols-2">
              <div><h3 className="px-4 pb-1">Month by month</h3><DataTable label="Month by month" rows={d.months} keyOf={(m) => m.month} columns={[{ key: "month", label: "Month", render: (m) => monthYear(m.month) }, { key: "income_paise", label: "Received", num: true, render: (m) => money(m.income_paise) }, { key: "expense_paise", label: "Spent", num: true, render: (m) => money(m.expense_paise) }]} /></div>
              <div><h3 className="px-4 pb-2">Where it went</h3><Bars label="Spending by category" format={money} rows={d.categories.map((c: Row) => ({ label: c.category, value: c.amount_paise }))} /></div>
            </div>
          </>
        )}
      </Load>
      <p className="border-t border-rule px-4 py-3 text-soft">This is a summary for the school's own use, not a statutory account. Salaries appear only when they are recorded as an expense.</p>
    </>
  );
}

/** Matches a bank statement against receipts by reference and amount. */
export function Reconciliation() {
  const { can } = useSession();
  const query = useApi("/finance/reconciliation");
  const input = useRef<HTMLInputElement>(null);
  const confirm = useConfirm();
  const upload = useAction((file: File) => api.upload<Row>("/finance/reconciliation/upload", file), { done: (r) => `${plural(r.added, "line")} added, ${count(r.matched)} matched${r.skipped ? `, ${r.skipped} already here` : ""}` });
  const set = useAction(({ id, ...values }: Row) => api.put(`/finance/reconciliation/${id}`, values), { done: "Saved" });
  return (
    <Page
      title="Bank matching" intro="Upload a bank statement to see which receipts have reached the account."
      actions={can("finance.write") && <><input ref={input} type="file" accept=".csv,.xlsx" className="sr-only" aria-label="Bank statement" onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) upload.mutate(file); }} /><Button look="primary" busy={upload.isPending} icon={<UploadSimple size={17} />} onClick={() => input.current?.click()}>Upload a statement</Button></>}
    >
      <Load query={query} rows={7}>
        {({ lines, not_in_bank }) => {
          const open = lines.filter((l: Row) => l.status === "unmatched");
          return (
            <>
              {!lines.length && <Notice title="No statement uploaded yet">Use a CSV or Excel file with the columns Date, Description, Reference and Amount. A line is matched when both the reference and the amount agree with a receipt.</Notice>}
              <Tabbed tabs={[
                { key: "lines", label: "Statement lines", count: open.length, hidden: !lines.length, content: () => (
                  <DataTable label="Statement lines" rows={lines} columns={[
                    { key: "date", label: "Date", render: (l) => date(l.posted_on) }, { key: "description", label: "Description", render: (l) => <span>{l.description}<span className="block text-xs text-soft">{l.reference}</span></span> },
                    { key: "amount_paise", label: "Credit", num: true, render: (l) => money(l.amount_paise) }, { key: "status", label: "Match", render: (l) => (l.receipt ? <span><Tag tone="good">{l.receipt}</Tag><span className="block text-xs text-soft">{l.student}</span></span> : <Status value={l.status} label={l.status === "unmatched" ? "No receipt found" : undefined} />) },
                  ]} actions={can("finance.write") ? (l) => (l.status === "unmatched" ? (
                    <span className="flex items-center gap-1.5">
                      <Select aria-label="Match to a receipt" className="!w-44" empty="Match to…" choices={not_in_bank.filter((p: Row) => p.amount_paise === l.amount_paise).map((p: Row) => [p.payment_id, `${p.receipt}, ${p.student}`])} value="" onChange={(event) => event.target.value && set.mutate({ id: l.id, payment_id: event.target.value })} />
                      <Button small onClick={async () => (await confirm({ title: "Ignore this line?", body: "Use this for credits that aren't fees, such as interest.", action: "Ignore" })) && set.mutate({ id: l.id, ignore: true })}>Ignore</Button>
                    </span>
                  ) : null) : undefined} />
                ) },
                { key: "missing", label: "Receipts not in the bank", count: not_in_bank.length, content: () => <DataTable label="Receipts not in the bank" rows={not_in_bank} keyOf={(p) => p.payment_id} columns={[{ key: "receipt", label: "Receipt" }, { key: "student", label: "Student" }, { key: "received_on", label: "Date", render: (p) => date(p.received_on) }, { key: "reference", label: "Reference", minor: true }, { key: "amount_paise", label: "Amount", num: true, render: (p) => money(p.amount_paise) }]} empty={<Empty title="Every receipt has been matched" />} /> },
              ]} />
            </>
          );
        }}
      </Load>
    </Page>
  );
}

