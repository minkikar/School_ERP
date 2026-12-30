import { useState } from "react";
import { useParams } from "react-router";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { ago, count, date, dateTime, money, moneyShort, monthYear, percent, plural, size, words } from "../lib/format";
import { useMe } from "../lib/session";
import { Button, Empty, Facts, Figures, Load, Notice, Pager, Status, Tag, cx } from "../ui/basic";
import { Bars, TimeChart } from "../ui/charts";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { type FieldSpec, Form, SearchBox, Select, Tick } from "../ui/form";
import { Plus } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { PlanTable, TicketThread } from "../staff/settings";

const useRole = () => useMe().user.platform_role ?? "";

export default function ConsoleHome() {
  const query = useApi("/platform/dashboard", undefined, { every: 120_000 });
  return (
    <Load query={query} rows={8}>
      {(d) => (
        <Page title="Satrika platform" aside={<>
          <Sheet title="Needs attention"><Figures items={[{ label: "Open tickets", value: count(d.tickets_open), to: "/console/tickets" }, { label: "New leads", value: count(d.leads_new), to: "/console/leads" }, { label: "Unpaid invoices", value: moneyShort(d.due_paise), to: "/console/invoices?status=due" }]} /></Sheet>
          <Sheet title="Trials ending soon">{d.trials_ending.length ? <ul className="divide-y divide-rule">{d.trials_ending.map((t: Row) => <li key={t.id} className="flex justify-between gap-3 px-4 py-2.5"><span>{t.name ?? t.school}</span><span className="text-soft">{date(t.period_end ?? t.ends_on)}</span></li>)}</ul> : <p className="px-4 pb-4 text-soft">None in the next week.</p>}</Sheet>
        </>}>
          <Sheet title="Subscriptions"><Figures items={[{ label: "Schools", value: count(Object.values(d.schools as Record<string, number>).reduce((a, b) => a + b, 0)), detail: `${d.schools.active ?? 0} active`, to: "/console/schools" }, { label: "Monthly recurring", value: money(d.mrr_paise) }, { label: "Yearly run rate", value: moneyShort(d.arr_paise) }, { label: "Kept as customers", value: percent(d.retention_percent) }]} /><p className="border-t border-rule px-4 py-3 text-soft">{Object.entries(d.subscriptions as Record<string, number>).map(([k, n]) => `${n} ${words(k).toLowerCase()}`).join(", ")}.</p></Sheet>
          <Sheet title="Money received" intro="Local installation: every payment here is simulated."><TimeChart label="Money received each month" shape="column" xLabel={(x) => monthYear(x).slice(0, 3)} data={d.revenue.map((r: Row) => ({ x: r.month, amount: r.amount_paise }))} series={[{ key: "amount", label: "Received" }]} format={money} axis={moneyShort} /></Sheet>
          <div className="grid gap-6 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <Sheet title="Students on Satrika"><TimeChart label="Students on Satrika" data={d.usage.map((u: Row) => ({ x: u.day, students: u.students }))} series={[{ key: "students", label: "Students" }]} format={count} /></Sheet>
            <Sheet title="Schools on each plan"><Bars label="Schools by plan" format={count} rows={d.by_plan.map((p: Row) => ({ label: p.plan, value: p.schools }))} /></Sheet>
          </div>
        </Page>
      )}
    </Load>
  );
}

export function Schools() {
  const [filters, set] = useFilters({ q: "", status: "", page: "1" });
  const query = useApi<Paged>("/platform/schools", filters, { keep: true });
  return (
    <Page title="Schools">
      <Sheet>
        <Toolbar><SearchBox className="min-w-44 flex-1 sm:max-w-xs" label="School, city or email" value={filters.q} onChange={(q) => set({ q })} /><Select aria-label="Status" className="!w-auto" empty="Every status" choices={["pending", "active", "suspended", "cancelled"]} value={filters.status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
        <DataTable label="Schools" rows={query.data?.items} error={query.error} to={(s) => `/console/schools/${s.id}`} columns={[{ key: "name", label: "School", render: (s) => <span className="font-medium">{s.name}<span className="block text-xs font-normal text-soft">{[s.city, s.state].filter(Boolean).join(", ")}</span></span> }, { key: "plan", label: "Plan" }, { key: "subscription", label: "Subscription", render: (s) => <Status value={s.subscription} /> }, { key: "students", label: "Students", num: true, render: (s) => count(s.students) }, { key: "period_end", label: "Paid until", minor: true, render: (s) => date(s.period_end) }, { key: "status", label: "Access", render: (s) => <Status value={s.status} /> }]} empty={<Empty title="No school matches" />} />
        {query.data && query.data.total > 0 && <Pager page={query.data.page} pages={query.data.pages} total={query.data.total} onPage={(page) => set({ page: String(page) })} noun="school" />}
      </Sheet>
    </Page>
  );
}

export function SchoolDetail() {
  const { id = "" } = useParams();
  const role = useRole();
  const query = useApi(`/platform/schools/${id}`);
  const [open, setOpen] = useState<"suspend" | "extend" | null>(null);
  const close = () => setOpen(null);
  const status = useAction((v: Row) => api.post(`/platform/schools/${id}/status`, v), { done: "Saved. The change applies straight away.", onDone: close, quiet: true });
  const extend = useAction((v: Row) => api.post(`/platform/schools/${id}/extend`, v), { done: "Period extended", onDone: close, quiet: true });
  const feature = useAction((features: Row) => api.put(`/platform/schools/${id}/features`, { features }), { done: "Features changed" });
  const owner = role === "owner";
  return (
    <Load query={query} rows={8}>
      {(d) => (
        <Page title={d.school.name} back={{ to: "/console/schools", label: "Schools" }} intro={<span className="flex flex-wrap items-center gap-3">{[d.school.city, d.school.state].filter(Boolean).join(", ")}<Status value={d.school.status} /></span>}
          actions={<>{["owner", "finance"].includes(role) && <Button onClick={() => setOpen("extend")}>Extend period</Button>}{owner && (d.school.status === "suspended" ? <Button look="primary" onClick={() => status.mutate({ status: "active", reason: "Restored from the console" })}>Restore access</Button> : <Button onClick={() => setOpen("suspend")}>Suspend</Button>)}</>}>
          <Notice>You can see billing, usage and support here. A school's own records stay private to the school.</Notice>
          <Sheet title="Subscription"><Facts columns={3} items={[["Plan", d.plan?.name], ["Status", <Status key="s" value={d.subscription?.status} />], ["Price", d.subscription ? `${money(d.subscription.price_paise)}, ${d.subscription.cycle}` : null], ["Period", d.subscription ? `${date(d.subscription.period_start)} to ${date(d.subscription.period_end)}` : null], ["Accounts", count(d.users)], ["Joined", date(d.school.created_at)], ["Contact", d.school.email], ["Phone", d.school.phone], ["Board", d.school.board_code?.toUpperCase()]]} /></Sheet>
          {d.usage.length > 1 && <Sheet title="Students over time"><TimeChart label="Students" data={d.usage.map((u: Row) => ({ x: u.day, students: u.students }))} series={[{ key: "students", label: "Students" }]} format={count} /></Sheet>}
          <Sheet title="Features" intro="Ticks beyond the plan are exceptions for this school."><div className="grid gap-x-6 px-4 pb-4 sm:grid-cols-2 lg:grid-cols-3">{Object.entries(d.feature_names as Record<string, string>).map(([key, label]) => { const inPlan = d.plan?.features.includes(key); return <Tick key={key} disabled={!owner} label={<>{label} {inPlan && <span className="text-xs text-soft">(in plan)</span>}</>} checked={d.features.includes(key)} onChange={(event) => feature.mutate({ ...d.subscription.feature_overrides, [key]: event.target.checked })} />; })}</div></Sheet>
          <Sheet title="Invoices"><InvoiceTable rows={d.invoices} /></Sheet>
          <Sheet title="Support"><DataTable label="Tickets" rows={d.tickets} to={(t) => `/console/tickets/${t.id}`} columns={[{ key: "subject", label: "Question" }, { key: "status", label: "Status", render: (t) => <Status value={t.status} /> }]} empty="No tickets" /></Sheet>
          <Modal open={open === "suspend"} onClose={close} title={`Suspend ${d.school.name}`}><Form danger fields={[{ name: "reason", label: "Reason", kind: "long_text", required: true, help: "Kept in the audit log." }]} submit="Suspend school" onCancel={close} onSubmit={(v) => status.mutateAsync({ status: "suspended", ...v })}><p className="text-soft">Nobody at the school can work until access is restored. No data is deleted.</p></Form></Modal>
          <Modal open={open === "extend"} onClose={close} title="Extend the current period"><Form fields={[{ name: "days", label: "Days", kind: "integer", required: true, min: 1, max: 365, default: 14 }, { name: "reason", label: "Reason", required: true }]} submit="Extend" onCancel={close} onSubmit={(v) => extend.mutateAsync(v)} /></Modal>
        </Page>
      )}
    </Load>
  );
}

function InvoiceTable({ rows, error, withSchool }: { rows?: Row[]; error?: any; withSchool?: boolean }) {
  const role = useRole();
  const [paying, setPaying] = useState<Row | null>(null);
  const paid = useAction((v: Row) => api.post(`/platform/invoices/${paying?.id}/paid`, v), { done: "Payment recorded", onDone: () => setPaying(null), quiet: true });
  return (
    <>
      <DataTable label="Invoices" rows={rows} error={error} columns={[{ key: "number", label: "Invoice", render: (i) => <span className="font-medium">{i.number}<span className="block text-xs font-normal text-soft">{withSchool ? i.school : i.description}</span></span> }, { key: "issued_on", label: "Issued", render: (i) => date(i.issued_on) }, { key: "due_on", label: "Due", minor: true, render: (i) => date(i.due_on) }, { key: "amount_paise", label: "Amount", num: true, render: (i) => money(i.amount_paise) }, { key: "status", label: "Status", render: (i) => <Status value={i.status} /> }]} actions={["owner", "finance"].includes(role) ? (i) => (i.status === "due" ? <Button small onClick={() => setPaying(i)}>Record payment</Button> : null) : undefined} empty="No invoices" />
      <Modal open={paying !== null} onClose={() => setPaying(null)} title={`Payment for ${paying?.number}`}><Form fields={[{ name: "method", label: "How", kind: "choice", required: true, choices: [["bank_transfer", "Bank transfer, checked by us"], ["simulated", "Simulated"]] }, { name: "reference", label: "Reference", required: true }]} submit="Record payment" onCancel={() => setPaying(null)} onSubmit={(v) => paid.mutateAsync(v)} /></Modal>
    </>
  );
}

export function Invoices() {
  const [filters, set] = useFilters({ status: "", page: "1" });
  const query = useApi<Paged>("/platform/invoices", filters, { keep: true });
  return <Page title="Invoices"><Sheet><Toolbar><Select aria-label="Status" className="!w-auto" empty="Every status" choices={["due", "paid", "void"]} value={filters.status} onChange={(event) => set({ status: event.target.value })} /></Toolbar><InvoiceTable rows={query.data?.items} error={query.error} withSchool />{query.data && query.data.total > 0 && <Pager page={query.data.page} pages={query.data.pages} total={query.data.total} onPage={(page) => set({ page: String(page) })} noun="invoice" />}</Sheet></Page>;
}

export function Plans() {
  const role = useRole();
  const query = useApi("/platform/plans");
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const save = useAction((v: Row) => (editing === "new" ? api.post("/platform/plans", v) : api.put(`/platform/plans/${(editing as Row).id}`, v)), { done: "Plan saved", onDone: () => setEditing(null), quiet: true });
  const fields = (names: Record<string, string>): FieldSpec[] => [
    { name: "name", label: "Name", required: true, half: true }, { name: "code", label: "Code", required: true, half: true, max_length: 40, help: "Lower-case letters, used in links." }, { name: "tagline", label: "One line about it", max_length: 160 }, { name: "monthly_paise", label: "Price a month", kind: "money", required: true }, { name: "annual_paise", label: "Price a year", kind: "money", required: true },
    { name: "student_limit", label: "Students", kind: "integer", min: 1, help: "Empty means unlimited." }, { name: "staff_limit", label: "Staff accounts", kind: "integer", min: 1 }, { name: "storage_mb", label: "Storage, MB", kind: "integer", min: 1 }, { name: "trial_days", label: "Trial days", kind: "integer", min: 0, max: 365, required: true, default: 30 }, { name: "position", label: "Order", kind: "integer", default: 0 },
    { name: "features", label: "Features", kind: "checks", choices: Object.entries(names) }, { name: "is_public", label: "Show on the pricing page", kind: "boolean", default: true }, { name: "is_active", label: "Can be bought", kind: "boolean", default: true },
  ];
  return (
    <Page title="Plans" intro="Prices shown to schools always come from here." actions={role === "owner" && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setEditing("new")}>New plan</Button>}>
      <Load query={query}>{(d) => <>
        <Sheet title="Monthly prices"><PlanTable plans={d.plans} names={d.features} cycle="monthly" action={(p) => <span className="flex items-center gap-2 font-normal"><span className="text-soft">{plural(p.schools, "school")}</span>{role === "owner" && <Button small onClick={() => setEditing(p)}>Edit</Button>}</span>} /></Sheet>
        <Drawer open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "New plan" : "Edit plan"}>{editing && <Form values={editing === "new" ? null : editing} fields={fields(d.features)} submit="Save plan" onCancel={() => setEditing(null)} onSubmit={(v) => save.mutateAsync({ student_limit: null, staff_limit: null, storage_mb: null, ...v })}><p className="text-soft">Schools keep the price they have until their current period ends.</p></Form>}</Drawer>
      </>}</Load>
    </Page>
  );
}

export function Tickets() {
  const [{ status }, set] = useFilters({ status: "" });
  const query = useApi<Row[]>("/platform/tickets", { status });
  return <Page title="Support"><Sheet><Toolbar><Select aria-label="Status" className="!w-auto" empty="Every status" choices={["open", "waiting", "resolved", "closed"]} value={status} onChange={(event) => set({ status: event.target.value })} /></Toolbar><DataTable label="Tickets" rows={query.data} error={query.error} to={(t) => `/console/tickets/${t.id}`} columns={[{ key: "subject", label: "Question", render: (t) => <span className="font-medium">{t.subject}<span className="block text-xs font-normal text-soft">{t.number}, {t.school}</span></span> }, { key: "priority", label: "Priority", render: (t) => (["high", "urgent"].includes(t.priority) ? <Tag tone="bad">{words(t.priority)}</Tag> : words(t.priority)) }, { key: "last_reply_at", label: "Last reply", render: (t) => (t.last_reply_at ? ago(t.last_reply_at) : "–") }, { key: "status", label: "Status", render: (t) => <Status value={t.status} /> }]} empty={<Empty title="No tickets here" />} /></Sheet></Page>;
}

export function Ticket() {
  const { id = "" } = useParams();
  return <TicketThread staff path={`/platform/tickets/${id}`} back={{ to: "/console/tickets", label: "Support" }} />;
}

export function Leads() {
  const query = useApi<Row[]>("/platform/leads");
  const move = useAction(({ id, status }: Row) => api.patch(`/platform/leads/${id}`, { status }), { done: "Saved" });
  return <Page title="Leads" intro="From the contact and demo request forms."><Sheet><DataTable label="Leads" rows={query.data} error={query.error} columns={[{ key: "name", label: "Who", render: (l) => <span className="font-medium">{l.name}<span className="block text-xs font-normal text-soft">{l.email}{l.phone && `, ${l.phone}`}</span></span> }, { key: "school", label: "School", render: (l) => <span>{l.school || "–"}{l.students && <span className="block text-xs text-soft">{l.students} students</span>}</span> }, { key: "message", label: "Message", render: (l) => <span className="line-clamp-3 max-w-[50ch]">{l.message}</span> }, { key: "kind", label: "Asked for", minor: true, render: (l) => (l.kind === "demo" ? "A demo" : "Contact") }, { key: "created_at", label: "When", minor: true, render: (l) => ago(l.created_at) }, { key: "status", label: "Status", render: (l) => <Select aria-label={`Status of ${l.name}`} className="!w-32" choices={["new", "contacted", "converted", "closed"]} value={l.status} onChange={(event) => move.mutate({ id: l.id, status: event.target.value })} /> }]} empty={<Empty title="No leads yet" />} /></Sheet></Page>;
}

export function PlatformNotices() {
  const query = useApi<Row[]>("/platform/notices");
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const save = useAction((v: Row) => (editing === "new" ? api.post("/platform/notices", v) : api.put(`/platform/notices/${(editing as Row).id}`, v)), { done: "Notice saved", onDone: () => setEditing(null), quiet: true });
  return (
    <Page title="Notices to schools" intro="Shown at the top of every school's screens while they are live." actions={<Button look="primary" onClick={() => setEditing("new")}>New notice</Button>}>
      <Sheet><DataTable label="Notices" rows={query.data} error={query.error} onRow={setEditing} columns={[{ key: "title", label: "Notice", render: (n) => <span className="font-medium">{n.title}<span className="line-clamp-1 block text-xs font-normal text-soft">{n.body}</span></span> }, { key: "starts_at", label: "From", render: (n) => dateTime(n.starts_at) }, { key: "ends_at", label: "Until", render: (n) => (n.ends_at ? dateTime(n.ends_at) : "No end") }, { key: "is_published", label: "Status", render: (n) => (n.is_published ? <Tag tone="good">Published</Tag> : <Tag>Draft</Tag>) }]} empty={<Empty title="No notices yet" />} /></Sheet>
      <Drawer open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "New notice" : "Edit notice"}>{editing && <Form values={editing === "new" ? { starts_at: new Date().toISOString() } : editing} fields={[{ name: "title", label: "Title", required: true, max_length: 160 }, { name: "body", label: "Message", kind: "long_text", required: true }, { name: "level", label: "Level", kind: "choice", required: true, default: "info", choices: [["info", "Information"], ["important", "Important"]] }, { name: "starts_at", label: "From", kind: "datetime", required: true }, { name: "ends_at", label: "Until", kind: "datetime" }, { name: "is_published", label: "Published", kind: "boolean" }]} submit="Save notice" onCancel={() => setEditing(null)} onSubmit={(v) => save.mutateAsync(v)} />}</Drawer>
    </Page>
  );
}

export function PlatformAudit() {
  const [filters, set] = useFilters({ q: "", page: "1" });
  const query = useApi<Paged>("/platform/audit", filters, { keep: true });
  return <Page title="Audit log" intro="What the platform team did. Entries can't be changed."><Sheet><Toolbar><SearchBox className="min-w-44 flex-1 sm:max-w-xs" label="Person or action" value={filters.q} onChange={(q) => set({ q })} /></Toolbar><DataTable label="Audit log" rows={query.data?.items} error={query.error} columns={[{ key: "summary", label: "What happened", render: (a) => a.summary || a.action }, { key: "school", label: "School", render: (a) => a.school ?? "–" }, { key: "actor", label: "Who" }, { key: "created_at", label: "When", render: (a) => dateTime(a.created_at) }]} empty={<Empty title="Nothing recorded yet" />} />{query.data && query.data.total > 0 && <Pager page={query.data.page} pages={query.data.pages} total={query.data.total} onPage={(page) => set({ page: String(page) })} noun="entry" />}</Sheet></Page>;
}

export function PlatformSettings() {
  const { user } = useMe();
  const role = useRole();
  const settings = useApi("/platform/settings");
  const team = useApi<Row[]>("/platform/team");
  const [inviting, setInviting] = useState(false);
  const confirm = useConfirm();
  const save = useAction((v: Row) => api.patch("/platform/settings", v), { done: "Saved", quiet: true });
  const invite = useAction((v: Row) => api.post("/platform/team", v), { done: "Invitation sent", onDone: () => setInviting(false), quiet: true });
  const remove = useAction((id: string) => api.delete(`/platform/team/${id}`), { done: "Access removed" });
  const owner = role === "owner";
  return (
    <Page title="Platform settings">
      <Tabbed tabs={[
        { key: "team", label: "Team", content: () => <DataTable label="Team" rows={team.data} error={team.error} columns={[{ key: "name", label: "Name", render: (t) => <span className="font-medium">{t.name}<span className="block text-xs font-normal text-soft">{t.email}</span></span> }, { key: "role", label: "Role", render: (t) => words(t.role) }, { key: "last_login_at", label: "Last signed in", render: (t) => (t.last_login_at ? ago(t.last_login_at) : "Never") }]} actions={owner ? (t) => (t.id === user.id ? <Tag>You</Tag> : <Menu label={`Actions for ${t.name}`} items={[{ label: "Remove access", danger: true, onSelect: async () => (await confirm({ title: `Remove ${t.name}?`, action: "Remove", danger: true })) && remove.mutate(t.id) }]} />) : undefined} /> },
        { key: "billing", label: "Billing rules", content: () => <Load query={settings}>{(s) => <div className="max-w-2xl pt-4"><Form key={JSON.stringify(s)} values={{ ...s, renewal_reminder_days: s.renewal_reminder_days.join(", ") }} fields={[{ name: "grace_days", label: "Days of grace after a missed payment", kind: "integer", min: 0, max: 90, required: true }, { name: "invoice_due_days", label: "Days to pay an invoice", kind: "integer", min: 0, max: 90, required: true }, { name: "renewal_reminder_days", label: "Remind before renewal, days", required: true, help: "Separate with commas." }]} submit="Save" onSubmit={(v) => save.mutateAsync({ ...v, renewal_reminder_days: String(v.renewal_reminder_days).split(",").map((n) => Number(n.trim())).filter((n) => Number.isInteger(n)) })} /></div>}</Load> },
        { key: "integrations", label: "Integrations", content: () => <Load query={settings}>{(s) => <DataTable label="Integrations" rows={s.integrations} keyOf={(i) => i.name} columns={[{ key: "name", label: "What for" }, { key: "provider", label: "Provider" }, { key: "state", label: "State", render: (i) => <Tag tone={i.state === "connected" ? "good" : "note"}>{({ local: "Local", simulated: "Simulated", connected: "Connected", off: "Off" })[i.state as "local"] ?? words(i.state)}</Tag> }]} />}</Load> },
      ]} actions={owner && <Button small onClick={() => setInviting(true)}>Invite a colleague</Button>} />
      <Drawer open={inviting} onClose={() => setInviting(false)} title="Invite a colleague"><Form fields={[{ name: "name", label: "Name", required: true }, { name: "email", label: "Email", kind: "email", required: true }, { name: "role", label: "Role", kind: "choice", required: true, choices: [["support", "Support"], ["finance", "Finance"], ["owner", "Owner"]] }]} submit="Send invitation" onCancel={() => setInviting(false)} onSubmit={(v) => invite.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

export function System() {
  const query = useApi("/platform/system", undefined, { every: 30_000 });
  return (
    <Page title="System health">
      <Load query={query} rows={8}>
        {(d) => (
          <>
            <Sheet title="Services"><ul className="divide-y divide-rule">{Object.entries(d.services as Record<string, Row>).map(([name, s]) => <li key={name} className="flex items-center justify-between gap-3 px-4 py-2.5"><span className="font-medium">{name}</span><span className="flex items-center gap-3 text-soft">{s.detail}<Tag tone={s.ok ? "good" : "bad"}>{s.ok ? "Working" : "Down"}</Tag></span></li>)}</ul></Sheet>
            <div className="grid items-start gap-6 md:grid-cols-2">
              <Sheet title="Background work"><Figures items={[{ label: "Waiting", value: count(d.queue.waiting) }, { label: "Failed", value: <span className={cx(d.queue.failed > 0 && "text-bad")}>{count(d.queue.failed)}</span> }, { label: "Database version", value: d.migration }]} /></Sheet>
              <Sheet title="Backups">{d.backups.length ? <ul className="divide-y divide-rule">{d.backups.slice(0, 6).map((b: Row) => <li key={b.name} className="flex justify-between gap-3 px-4 py-2.5"><span className="truncate">{b.name}</span><span className="flex-none text-soft">{size(b.bytes)}, {ago(b.at)}</span></li>)}</ul> : <p className="px-4 pb-4 text-soft">No backup found. Run <code className="rounded-sm bg-panel px-1">scripts/backup.ps1</code> to make one.</p>}</Sheet>
            </div>
            <Sheet title="Largest tables" intro={`${size(d.database_bytes)} in all`}><DataTable label="Tables" rows={d.tables} keyOf={(t) => t.table} columns={[{ key: "table", label: "Table" }, { key: "rows", label: "Rows", num: true, render: (t) => count(t.rows) }, { key: "bytes", label: "Size", num: true, render: (t) => size(t.bytes) }]} /></Sheet>
          </>
        )}
      </Load>
    </Page>
  );
}
