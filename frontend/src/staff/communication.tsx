import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { ago, clock, count, date, dateTime, longDate, words } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Avatar, Button, Empty, Facts, Load, Notice, Pager, Person, Status, Tag, cx } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Checks, Field, Form, Input, Lookup, SearchBox, Select, Textarea, Tick } from "../ui/form";
import { ArrowLeft, Plus } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Attachments, FileLinks } from "./attachments";
import { useSections, useStructure } from "./pickers";

const WHO: [string, string][] = [["parents", "Parents"], ["students", "Students"], ["staff", "Staff"]];
const CHANNELS: [string, string][] = [["email", "Email"], ["sms", "SMS"], ["whatsapp", "WhatsApp"], ["push", "Phone notification"]];

export default function Circulars() {
  const { can } = useSession();
  const [search, setSearch] = useSearchParams();
  const [writing, setWriting] = useState<Row | "new" | null>(search.get("new") ? "new" : null);
  return (
    <Page title="Circulars" actions={can("communication.send") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setWriting("new")}>Write a circular</Button>}>
      <Tabbed tabs={[
        { key: "list", label: "Circulars", content: () => <CircularList onEdit={setWriting} /> },
        { key: "deliveries", label: "Deliveries", hidden: !can("communication.approve", "school.write"), content: () => <Deliveries /> },
      ]} />
      <Drawer wide open={writing !== null} onClose={() => { setWriting(null); setSearch({}); }} title={writing === "new" ? "Write a circular" : "Edit circular"}>{writing && <CircularEditor value={writing === "new" ? null : writing} onDone={() => { setWriting(null); setSearch({}); }} />}</Drawer>
    </Page>
  );
}

function audienceText(row: Row, sections: [string, string][], classes: Row[]) {
  const who = row.audience.audience.map((w: string) => WHO.find(([key]) => key === w)?.[1].toLowerCase()).join(", ");
  const where = [...row.audience.class_ids.map((id: string) => classes.find((c) => c.id === id)?.name), ...row.audience.section_ids.map((id: string) => sections.find(([key]) => key === id)?.[1])].filter(Boolean);
  return `${who[0]?.toUpperCase() ?? ""}${who.slice(1)}${where.length ? ` of ${where.join(", ")}` : ", whole school"}`;
}

function CircularList({ onEdit }: { onEdit: (row: Row) => void }) {
  const [{ status }, set] = useFilters({ status: "" });
  const { can } = useSession();
  const query = useApi<Row[]>("/announcements", { status });
  const sections = useSections();
  const classes = useStructure();
  const confirm = useConfirm();
  const [returning, setReturning] = useState<Row | null>(null);
  const submit = useAction((id: string) => api.post<Row>(`/announcements/${id}/submit`), { done: (r) => (r.status === "published" ? "Circular sent" : r.status === "scheduled" ? "Circular scheduled" : "Sent for approval") });
  const decide = useAction(({ id, ...v }: Row) => api.post(`/announcements/${id}/decide`, v), { done: (_, v) => (v.approve ? "Circular approved" : "Returned to the writer"), onDone: () => setReturning(null), quiet: true });
  const remove = useAction((id: string) => api.delete(`/announcements/${id}`), { done: "Circular deleted" });
  return (
    <>
      <Toolbar><Select aria-label="Status" className="!w-auto" empty="All circulars" choices={[["draft", "Drafts"], ["pending", "Waiting for approval"], ["scheduled", "Scheduled"], ["published", "Sent"], ["returned", "Returned"]]} value={status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
      <Load query={query}>{(rows) => !rows.length ? <Empty title="No circulars here" /> : (
        <ul className="divide-y divide-rule">{rows.map((a) => (
          <li key={a.id} className="px-4 py-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1"><h3 className="flex flex-wrap items-center gap-2">{a.title}{a.category === "emergency" && <Tag tone="bad">Emergency</Tag>}<Status value={a.status} label={a.status === "published" ? "Sent" : a.status === "pending" ? "Waiting for approval" : undefined} /></h3><p className="text-xs text-soft">{audienceText(a, sections, classes)}. {a.author}, {a.published_at ? date(a.published_at) : a.publish_at ? `goes out ${dateTime(a.publish_at)}` : `written ${ago(a.created_at)}`}{a.status === "published" && a.recipients > 0 && `. Read by ${count(a.read)} of ${count(a.recipients)}`}</p></div>
              <span className="flex items-center gap-1.5">
                {a.own && ["draft", "returned"].includes(a.status) && <><Button small onClick={() => onEdit(a)}>Edit</Button><Button small look="primary" busy={submit.isPending} onClick={() => submit.mutate(a.id)}>Send</Button><Menu label={`Actions for ${a.title}`} items={[{ label: "Delete", danger: true, onSelect: async () => (await confirm({ title: "Delete this circular?", action: "Delete", danger: true })) && remove.mutate(a.id) }]} /></>}
                {a.status === "pending" && can("communication.approve") && (a.own ? <span className="text-soft">Someone else must approve this</span> : <><Button small look="primary" onClick={() => decide.mutate({ id: a.id, approve: true, note: "" })}>Approve and send</Button><Button small onClick={() => setReturning(a)}>Return</Button></>)}
              </span>
            </div>
            <p className="mt-1.5 max-w-[75ch] whitespace-pre-line">{a.body}</p>
            {a.review_note && a.status === "returned" && <div className="mt-2"><Notice tone="warn" title="Returned with a note">{a.review_note}</Notice></div>}
          </li>
        ))}</ul>
      )}</Load>
      <Modal open={returning !== null} onClose={() => setReturning(null)} title="Return to the writer"><Form fields={[{ name: "note", label: "What needs to change?", kind: "long_text", required: true, max_length: 500 }]} submit="Return" onCancel={() => setReturning(null)} onSubmit={(v) => decide.mutateAsync({ id: returning?.id, approve: false, ...v })} /></Modal>
    </>
  );
}

function CircularEditor({ value, onDone }: { value: Row | null; onDone: () => void }) {
  const { scope } = useMe();
  const classes = useStructure();
  const sections = useSections();
  const [saved, setSaved] = useState<Row | null>(value);
  const [title, setTitle] = useState<string>(value?.title ?? "");
  const [body, setBody] = useState<string>(value?.body ?? "");
  const [category, setCategory] = useState<string>(value?.category ?? "circular");
  const [who, setWho] = useState<string[]>(value?.audience.audience ?? ["parents"]);
  const [where, setWhere] = useState<string>(value ? (value.audience.section_ids.length ? "sections" : value.audience.class_ids.length ? "classes" : "school") : scope === "school" ? "school" : "sections");
  const [classIds, setClassIds] = useState<string[]>(value?.audience.class_ids ?? []);
  const [sectionIds, setSectionIds] = useState<string[]>(value?.audience.section_ids ?? []);
  const [channels, setChannels] = useState<string[]>(value?.channels ?? ["email"]);
  const [later, setLater] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const draft = () => ({ title, body, category, channels, audience: { audience: who, class_ids: where === "classes" ? classIds : [], section_ids: where === "sections" ? sectionIds : [] }, publish_at: later ? new Date(`${later}:00+05:30`).toISOString() : null });
  const save = useAction(async (send: boolean) => {
    const row = saved ? await api.put<Row>(`/announcements/${saved.id}`, draft()) : await api.post<Row>("/announcements", draft());
    setSaved(row);
    return send ? api.post<Row>(`/announcements/${row.id}/submit`) : row;
  }, { quiet: true, done: (r, send) => (!send ? "Draft saved" : r.status === "published" ? "Circular sent" : r.status === "scheduled" ? "Circular scheduled" : "Sent for approval"), onDone: (_, send) => send && onDone() });
  const run = (send: boolean) => {
    const found: Record<string, string> = {};
    if (!title.trim()) found.title = "This is required.";
    if (!body.trim()) found.body = "This is required.";
    if (!who.length) found.audience = "Choose who should receive this.";
    if ((where === "classes" && !classIds.length) || (where === "sections" && !sectionIds.length)) found.where = "Choose at least one.";
    setErrors(found);
    if (!Object.keys(found).length) save.mutateAsync(send).catch((e) => setErrors(e.fields ?? {}));
  };
  return (
    <div className="space-y-5 px-5 pb-24">
      <Field label="Title" error={errors.title}>{(ids) => <Input {...ids} value={title} maxLength={160} onChange={(event) => setTitle(event.target.value)} />}</Field>
      <Field label="Message" error={errors.body}>{(ids) => <Textarea {...ids} rows={9} value={body} onChange={(event) => setBody(event.target.value)} />}</Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Type">{(ids) => <Select {...ids} choices={["circular", "notice", "homework", "event", "emergency"]} value={category} onChange={(event) => setCategory(event.target.value)} />}</Field>
        <Field label="Send later" required={false} help="Leave empty to send as soon as it is approved.">{(ids) => <Input {...ids} type="datetime-local" value={later} onChange={(event) => setLater(event.target.value)} />}</Field>
      </div>
      <fieldset><legend className="mb-1 font-medium">Who receives it</legend><Checks label="Who receives it" choices={scope === "school" ? WHO : WHO.slice(0, 2)} value={who} onChange={setWho} />{errors.audience && <p role="alert" className="text-xs font-medium text-bad">{errors.audience}</p>}</fieldset>
      <fieldset>
        <legend className="mb-1 font-medium">From where</legend>
        <div className="mb-2 flex flex-wrap gap-x-5">{([["school", "Whole school"], ["classes", "Some classes"], ["sections", "Some sections"]] as const).filter(([key]) => scope === "school" || key === "sections").map(([key, label]) => <label key={key} className="flex items-center gap-2 py-1"><input type="radio" name="where" className="size-4.5 accent-(--color-brand)" checked={where === key} onChange={() => setWhere(key)} />{label}</label>)}</div>
        {where === "classes" && <Checks label="Classes" choices={classes.map((c) => [c.id, c.name])} value={classIds} onChange={setClassIds} />}
        {where === "sections" && <Checks label="Sections" choices={sections} value={sectionIds} onChange={setSectionIds} />}
        {errors.where && <p role="alert" className="text-xs font-medium text-bad">{errors.where}</p>}
      </fieldset>
      <fieldset><legend className="mb-1 font-medium">Also send by</legend><Checks label="Also send by" choices={CHANNELS} value={channels} onChange={setChannels} /><p className="text-xs text-soft">It always appears in the app. Other channels work only when the school has switched them on.</p></fieldset>
      <section><h3 className="mb-1">Attachments</h3>{saved ? <div className="rounded-md border border-line"><Attachments entity="announcements" id={saved.id} kind="notice" canWrite labels={["Consent form", "Schedule", "Menu"]} empty="No files yet" /></div> : <p className="text-soft">Save a draft first, then add files.</p>}</section>
      <div className="fixed right-0 bottom-0 flex w-full justify-end gap-2 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><Button onClick={() => run(false)} busy={save.isPending}>Save draft</Button><Button look="primary" onClick={() => run(true)} busy={save.isPending}>{later ? "Schedule" : "Send"}</Button></div>
    </div>
  );
}

function Deliveries() {
  const [filters, set] = useFilters({ status: "", channel: "", page: "1" });
  const query = useApi<Paged & { counts: Row[] }>("/deliveries", filters, { keep: true });
  const total = (status: string) => query.data?.counts.filter((c) => c.status === status).reduce((sum, c) => sum + c.count, 0) ?? 0;
  return (
    <>
      <Toolbar><Select aria-label="Channel" className="!w-auto" empty="Every channel" choices={CHANNELS} value={filters.channel} onChange={(event) => set({ channel: event.target.value })} /><Select aria-label="Status" className="!w-auto" empty="Every status" choices={["queued", "sent", "simulated", "failed"]} value={filters.status} onChange={(event) => set({ status: event.target.value })} />{query.data && <span className="ml-auto text-soft">{count(total("sent"))} sent, {count(total("simulated"))} simulated, {count(total("failed"))} failed</span>}</Toolbar>
      <DataTable label="Deliveries" rows={query.data?.items} error={query.error} columns={[{ key: "recipient", label: "To" }, { key: "subject", label: "Message", render: (d) => d.subject ?? d.title ?? "–" }, { key: "channel", label: "Channel", render: (d) => CHANNELS.find(([key]) => key === d.channel)?.[1] }, { key: "created_at", label: "When", render: (d) => dateTime(d.created_at) }, { key: "status", label: "Status", render: (d) => <Status value={d.status} /> }, { key: "error", label: "Problem", minor: true }]} empty={<Empty title="Nothing has been sent yet">Email goes to the local test inbox. SMS, WhatsApp and phone notifications are simulated until a provider is connected.</Empty>} />
      {query.data && query.data.total > 0 && <Pager page={query.data.page} pages={query.data.pages} total={query.data.total} onPage={(page) => set({ page: String(page) })} noun="message" />}
    </>
  );
}

/** Circulars as their readers see them. Shared by staff, parents and students. */
export function Notices() {
  const query = useApi<Row[]>("/notices");
  const { reload } = useSession();
  const [open, setOpen] = useState<string | null>(null);
  const read = useAction((id: string) => api.post("/notifications/read", {}, { notification_id: id }), { refresh: ["/notices", "/notifications"], onDone: () => void reload() });
  const show = (n: Row) => { setOpen(open === n.id ? null : n.id); if (!n.read) read.mutate(n.notification_id); };
  return (
    <Page title="Circulars">
      <Sheet><Load query={query}>{(rows) => !rows.length ? <Empty title="No circulars yet">Messages from the school appear here.</Empty> : (
        <ul className="divide-y divide-rule">{rows.map((n) => (
          <li key={n.id}>
            <button type="button" aria-expanded={open === n.id} onClick={() => show(n)} className="flex w-full items-start gap-3 px-4 py-3.5 text-left hover:bg-canvas"><span aria-hidden className={cx("mt-2 size-2 flex-none rounded-full", n.read ? "bg-transparent" : "bg-brand")} /><span className="min-w-0 flex-1"><span className={cx("block text-base", !n.read && "font-semibold")}>{n.title}{!n.read && <span className="sr-only"> (new)</span>}</span>{open !== n.id && <span className="line-clamp-1 text-soft">{n.body}</span>}</span><span className="flex-none text-xs text-soft">{date(n.published_at)}</span></button>
            {open === n.id && <div className="px-4 pb-5 pl-9"><p className="max-w-[70ch] whitespace-pre-line">{n.body}</p><FileLinks files={n.files} /></div>}
          </li>
        ))}</ul>
      )}</Load></Sheet>
    </Page>
  );
}

// Messages ----------------------------------------------------------------------------------------------------------

export function Messages() {
  const [search, setSearch] = useSearchParams();
  const current = search.get("c");
  const { portal } = useMe();
  const list = useApi<Row[]>("/conversations", undefined, { every: 30_000 });
  const [starting, setStarting] = useState(false);
  const open = (id: string | null) => setSearch(id ? { c: id } : {});
  return (
    <Page title="Messages" intro={portal === "parent" ? "Write to your child's teachers. They usually reply on school days." : "Conversations with parents about their children."} actions={<Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setStarting(true)}>New message</Button>}>
      <section className="hang grid bg-paper md:h-[calc(100dvh-15rem)] md:min-h-96 md:grid-cols-[300px_minmax(0,1fr)]">
        <div className={cx("min-h-0 overflow-y-auto md:border-r md:border-rule", current && "max-md:hidden")}>
          <Load query={list}>{(rows) => !rows.length ? <Empty title="No messages yet" /> : <ul className="divide-y divide-rule">{rows.map((c) => <li key={c.id}><button type="button" aria-current={c.id === current || undefined} onClick={() => open(c.id)} className="flex w-full items-start gap-2.5 px-4 py-3 text-left hover:bg-canvas aria-[current=true]:bg-brand-wash"><Avatar name={c.with ?? "?"} size={34} /><span className="min-w-0 flex-1"><span className={cx("block truncate", c.unread ? "font-semibold" : "font-medium")}>{c.with}</span><span className="block truncate text-xs text-soft">About {c.student}</span><span className={cx("block truncate", !c.unread && "text-soft")}>{c.preview}</span></span>{c.unread && <span aria-label="Unread" className="mt-2 size-2 flex-none rounded-full bg-brand" />}</button></li>)}</ul>}</Load>
        </div>
        <div className={cx("flex min-h-0 flex-col", !current && "max-md:hidden")}>{current ? <Thread id={current} onBack={() => open(null)} /> : <div className="m-auto"><Empty title="Choose a conversation" /></div>}</div>
      </section>
      <Drawer open={starting} onClose={() => setStarting(false)} title="New message"><NewMessage onDone={(id) => { setStarting(false); open(id); }} /></Drawer>
    </Page>
  );
}

function Thread({ id, onBack }: { id: string; onBack: () => void }) {
  const query = useApi(`/conversations/${id}`, undefined, { every: 10_000 });
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const send = useAction(() => api.post(`/conversations/${id}/messages`, { body: text.trim() }), { refresh: ["/conversations"], onDone: () => setText("") });
  const size = query.data?.messages.length;
  useEffect(() => void end.current?.scrollIntoView({ block: "nearest" }), [size, id]);
  return (
    <Load query={query}>
      {(d) => (
        <>
          <header className="flex items-center gap-2 border-b border-rule px-4 py-2.5"><button type="button" aria-label="Back to all messages" onClick={onBack} className="rounded-sm p-1.5 md:hidden"><ArrowLeft size={18} /></button><Person name={d.with} detail={`About ${d.student}`} /></header>
          <ol className="min-h-60 flex-1 space-y-3 overflow-y-auto px-4 py-4">{d.messages.map((m: Row, i: number) => { const day = longDate(m.created_at); return <li key={m.id}>{(i === 0 || longDate(d.messages[i - 1].created_at) !== day) && <p className="my-3 text-center text-xs text-soft">{day}</p>}<div className={cx("max-w-[85%] rounded-lg px-3.5 py-2 sm:max-w-[70%]", m.own ? "ml-auto bg-brand text-(--on-school,#fff)" : "bg-panel")}><p className="whitespace-pre-line">{m.body}</p><p className={cx("mt-0.5 text-right text-xs", m.own ? "opacity-85" : "text-soft")}>{clock(m.created_at)}</p></div></li>; })}<div ref={end} /></ol>
          <form className="flex items-end gap-2 border-t border-rule px-4 py-3" onSubmit={(event) => { event.preventDefault(); if (text.trim()) send.mutate(); }}><Textarea aria-label="Your message" className="!min-h-11 flex-1" rows={1} value={text} maxLength={4000} placeholder="Write a message" onChange={(event) => setText(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && text.trim()) send.mutate(); }} /><Button type="submit" look="primary" busy={send.isPending} disabled={!text.trim()}>Send</Button></form>
        </>
      )}
    </Load>
  );
}

function NewMessage({ onDone }: { onDone: (id: string) => void }) {
  const contacts = useApi<Row[]>("/conversations/contacts");
  const [find, setFind] = useState("");
  const [to, setTo] = useState<Row | null>(null);
  const start = useAction((v: Row) => api.post<Row>("/conversations", { ...v, student_id: to?.student_id, guardian_id: to?.guardian_id ?? null, employee_id: to?.employee_id ?? null }), { done: "Message sent", onDone: (r) => onDone(r.id ?? r.conversation_id), quiet: true });
  const shown = contacts.data?.filter((c) => `${c.name} ${c.student} ${c.detail}`.toLowerCase().includes(find.toLowerCase())).slice(0, 60) ?? [];
  if (to) return <><div className="flex items-center justify-between gap-3 px-5 pb-4"><Person name={to.name} detail={`About ${to.student}`} /><Button small onClick={() => setTo(null)}>Change</Button></div><Form fields={[{ name: "body", label: "Message", kind: "long_text", required: true, max_length: 4000 }]} submit="Send" onSubmit={(v) => start.mutateAsync(v)} /></>;
  return <Load query={contacts}>{(rows) => !rows.length ? <Empty title="Nobody to write to yet">Parents appear here once they use Satrika.</Empty> : <div className="px-5 pb-5"><SearchBox label="Find a person" value={find} onChange={setFind} /><ul className="mt-2 divide-y divide-rule">{shown.map((c) => <li key={`${c.student_id}${c.guardian_id ?? c.employee_id}${c.detail}`}><button type="button" onClick={() => setTo(c)} className="w-full py-2.5 text-left hover:bg-canvas"><Person name={c.name} detail={`${c.detail}${c.detail.includes(c.student) ? "" : `, for ${c.student}`}`} /></button></li>)}</ul></div>}</Load>;
}

// Complaints ---------------------------------------------------------------------------------------------------------

export function Complaints() {
  const [{ status }, set] = useFilters({ status: "" });
  const query = useApi<Row[]>("/complaints", { status });
  return (
    <Page title="Complaints" intro="Every complaint has an owner and a date to answer by. Overdue ones go to the principal by themselves.">
      <Sheet>
        <Toolbar><Select aria-label="Status" className="!w-auto" empty="All complaints" choices={[["open", "Open"], ["in_progress", "In progress"], ["resolved", "Resolved"], ["closed", "Closed"]]} value={status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
        <DataTable label="Complaints" rows={query.data} error={query.error} to={(c) => `/app/complaints/${c.id}`} columns={[
          { key: "subject", label: "Complaint", render: (c) => <span className="font-medium">{c.subject}<span className="block text-xs font-normal text-soft">{c.number}, {words(c.category).toLowerCase()}</span></span> }, { key: "raised_by_name", label: "From", render: (c) => <span>{c.raised_by_name}{c.student && <span className="block text-xs text-soft">For {c.student}</span>}</span> },
          { key: "owner", label: "Handled by", render: (c) => c.owner ?? <span className="text-soft">Nobody yet</span> }, { key: "due_on", label: "Answer by", render: (c) => <span className={cx(c.is_overdue && "font-medium text-bad")}>{date(c.due_on)}</span> }, { key: "status", label: "Status", render: (c) => <Status value={c.status} /> },
        ]} empty={<Empty title="No complaints here" />} />
      </Sheet>
    </Page>
  );
}

export function ComplaintPage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const query = useApi(`/complaints/${id}`);
  const [note, setNote] = useState("");
  const [internal, setInternal] = useState(false);
  const [resolving, setResolving] = useState(false);
  const update = useAction((v: Row) => api.patch(`/complaints/${id}`, { note: "", ...v }), { done: "Complaint updated", onDone: () => { setNote(""); setResolving(false); }, quiet: true });
  return (
    <Load query={query} rows={7}>
      {(c) => (
        <Page title={c.subject} back={{ to: "/app/complaints", label: "Complaints" }} intro={<span className="flex flex-wrap items-center gap-3">{c.number}<Status value={c.is_overdue ? "overdue" : c.status} /></span>}
          actions={can("complaints.write") && <>{["open", "in_progress"].includes(c.status) && <Button look="primary" onClick={() => setResolving(true)}>Resolve</Button>}{c.status === "open" && <Button onClick={() => update.mutate({ status: "in_progress" })}>Start work</Button>}{c.status === "resolved" && <Button onClick={() => update.mutate({ status: "closed" })}>Close</Button>}</>}
          aside={<Sheet title="Details"><Facts columns={1} items={[["From", c.raised_by_name], ["Student", c.student], ["About", words(c.category)], ["Received", dateTime(c.created_at)], ["Answer by", date(c.due_on)]]} />{can("complaints.write") && <div className="px-4 pb-4"><label><span className="mb-1 block text-xs text-soft">Handled by</span><Lookup table="employees" value={c.assigned_to ?? ""} onChange={(next) => next && update.mutate({ assigned_to: next })} placeholder="Choose someone" /></label></div>}</Sheet>}>
          <Sheet><p className="max-w-[75ch] px-4 py-4 text-base whitespace-pre-line">{c.body}</p></Sheet>
          {c.resolution && <Notice tone="good" title="How it was resolved">{c.resolution}</Notice>}
          <Sheet title="Updates">
            <ol className="divide-y divide-rule">{c.updates.map((u: Row) => <li key={u.id} className={cx("px-4 py-3", u.is_internal && "bg-warn-wash")}><p className="flex flex-wrap justify-between gap-2 text-xs text-soft"><span className="font-medium text-ink">{u.author_name}{u.is_internal && " (staff only)"}</span>{dateTime(u.created_at)}</p><p className="mt-0.5 max-w-[75ch] whitespace-pre-line">{u.body}</p></li>)}{!c.updates.length && <li className="px-4 pb-3 text-soft">No updates yet.</li>}</ol>
            {can("complaints.write") && c.status !== "closed" && <form className="space-y-2 border-t border-rule px-4 py-3" onSubmit={(event) => { event.preventDefault(); if (note.trim()) update.mutate({ note, is_internal: internal }); }}><Textarea aria-label="Write an update" placeholder="Write an update" rows={3} value={note} onChange={(event) => setNote(event.target.value)} /><div className="flex flex-wrap items-center justify-between gap-2"><Tick label="Only staff can see this" checked={internal} onChange={(event) => setInternal(event.target.checked)} /><Button type="submit" look="primary" disabled={!note.trim()} busy={update.isPending}>Add update</Button></div></form>}
          </Sheet>
          <Modal open={resolving} onClose={() => setResolving(false)} title="Resolve this complaint"><Form fields={[{ name: "resolution", label: "What was done?", kind: "long_text", required: true, max_length: 1000, help: "The family sees this." }]} submit="Mark as resolved" onCancel={() => setResolving(false)} onSubmit={(v) => update.mutateAsync({ status: "resolved", ...v })} /></Modal>
        </Page>
      )}
    </Load>
  );
}

// Parent meetings ------------------------------------------------------------------------------------------------------

export function Meetings() {
  const query = useApi<Row[]>("/meetings");
  const { can } = useSession();
  const classes = useStructure();
  const [planning, setPlanning] = useState(false);
  const [open, setOpen] = useState<Row | null>(null);
  const plan = useAction((v: Row) => api.post("/meetings", v), { done: "Meeting planned. Parents can book a time.", onDone: () => setPlanning(false), quiet: true });
  return (
    <Page title="Parent meetings" actions={can("communication.send") && <Button look="primary" onClick={() => setPlanning(true)}>Plan a meeting day</Button>}>
      <Sheet><DataTable label="Meeting days" rows={query.data} error={query.error} onRow={setOpen} columns={[{ key: "title", label: "Meeting", render: (m) => <span className="font-medium">{m.title}<span className="block text-xs font-normal text-soft">{m.venue}</span></span> }, { key: "held_on", label: "Date", render: (m) => date(m.held_on) }, { key: "classes", label: "Classes", render: (m) => classes.filter((c) => m.class_ids.includes(c.id)).map((c) => c.name).join(", ") }, { key: "booked", label: "Booked", num: true, render: (m) => `${m.booked} of ${m.slots}` }]} empty={<Empty title="No meetings planned">Satrika makes a list of times for every teacher of the classes you choose. Parents book their own.</Empty>} /></Sheet>
      <Drawer open={planning} onClose={() => setPlanning(false)} title="Plan a meeting day"><Form fields={[{ name: "title", label: "Title", required: true, default: "Parent-teacher meeting" }, { name: "held_on", label: "Date", kind: "date", required: true }, { name: "venue", label: "Place", half: true }, { name: "starts_at", label: "From", kind: "time", required: true, default: "09:00" }, { name: "ends_at", label: "To", kind: "time", required: true, default: "12:00" }, { name: "minutes", label: "Minutes for each family", kind: "integer", required: true, default: 10, min: 5, max: 60 }, { name: "class_ids", label: "Classes", kind: "checks", required: true, choices: classes.map((c) => [c.id, c.name]) }]} submit="Plan meeting" onCancel={() => setPlanning(false)} onSubmit={(v) => plan.mutateAsync(v)} /></Drawer>
      <Drawer wide open={open !== null} onClose={() => setOpen(null)} title={open ? `${open.title}, ${date(open.held_on)}` : ""}>{open && <Slots meeting={open.id} />}</Drawer>
    </Page>
  );
}

function Slots({ meeting }: { meeting: string }) {
  const { portal, employee_id } = useMe();
  const [mine, setMine] = useState(portal === "teacher");
  const query = useApi<Row[]>(`/meetings/${meeting}/slots`, { mine });
  const [writing, setWriting] = useState<Row | null>(null);
  const write = useAction((v: Row) => api.patch(`/meeting-slots/${writing?.id}`, v), { done: "Summary saved", onDone: () => setWriting(null), quiet: true });
  return (
    <>
      <Toolbar><Tick label="Only my times" checked={mine} onChange={(event) => setMine(event.target.checked)} /></Toolbar>
      <DataTable label="Times" rows={query.data} error={query.error} columns={[{ key: "starts_at", label: "Time", render: (s) => clock(s.starts_at) }, { key: "teacher", label: "Teacher" }, { key: "student", label: "Family", render: (s) => (s.student ? <span>{s.student}<span className="block text-xs text-soft">{s.guardian}</span></span> : <span className="text-soft">Free</span>) }, { key: "summary", label: "Summary", minor: true }]} actions={(s) => (s.student && s.employee_id === employee_id ? <Button small onClick={() => setWriting(s)}>{s.summary ? "Edit summary" : "Write summary"}</Button> : null)} />
      <Modal open={writing !== null} onClose={() => setWriting(null)} title={`Meeting about ${writing?.student ?? ""}`}>{writing && <Form values={writing} fields={[{ name: "summary", label: "Summary", kind: "long_text", required: true, max_length: 1000, help: "The family can read this." }]} submit="Save summary" onCancel={() => setWriting(null)} onSubmit={(v) => write.mutateAsync(v)} />}</Modal>
    </>
  );
}

