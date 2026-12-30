import { type ReactNode, useState } from "react";
import { NavLink, Outlet, useParams } from "react-router";
import { type Paged, type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { ago, count, date, dateTime, money, plural, size, words } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import type { Permission } from "../lib/names";
import { Button, Empty, Facts, Figures, Load, Meter, Notice, Pager, Person, Status, Tag, TextLink, cx, useStoredUrl } from "../ui/basic";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { Field, FilePick, Form, Input, SearchBox, Select, Tick, WEEKDAYS } from "../ui/form";
import { Check, Plus } from "../ui/icons";
import { Menu, Page, Sheet, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Register } from "./register";
import { NewLogin } from "./students";

const PAGES: { to: string; label: string; needs: Permission[] }[] = [
  { to: "", label: "School", needs: ["school.read"] }, { to: "rules", label: "How things work", needs: ["school.read"] }, { to: "people", label: "People and access", needs: ["users.read"] }, { to: "roles", label: "Roles", needs: ["roles.read"] },
  { to: "campuses", label: "Campuses", needs: ["school.read"] }, { to: "privacy", label: "Privacy", needs: ["privacy.read"] }, { to: "audit", label: "Audit log", needs: ["audit.read"] }, { to: "plan", label: "Plan and billing", needs: ["subscription.read"] },
];

export default function Settings() {
  const { can, has } = useSession();
  const shown = PAGES.filter((p) => can(...p.needs) && (p.to !== "campuses" || has("multi_campus")));
  return (
    <Page title="Settings">
      <div className="grid items-start gap-6 lg:grid-cols-[190px_minmax(0,1fr)]">
        <nav aria-label="Settings" className="flex gap-1 overflow-x-auto lg:sticky lg:top-20 lg:flex-col">{shown.map((p) => <NavLink key={p.to} to={p.to} end className="nav-link whitespace-nowrap">{p.label}</NavLink>)}</nav>
        <div className="min-w-0 space-y-7"><Outlet /></div>
      </div>
    </Page>
  );
}

export function SchoolProfile() {
  const { can, has, reload } = useSession();
  const query = useApi("/school");
  const save = useAction((v: Row) => api.patch("/school", v), { done: "Saved", onDone: () => void reload(), quiet: true });
  const write = can("school.write");
  return (
    <Load query={query}>
      {(s) => (
        <>
          {!s.principal_name && write && <Notice>Add your principal's name and affiliation number. They are printed on certificates and report cards.</Notice>}
          <Sheet title="School details" className="max-w-3xl">
            {write ? <Form key={s.updated_at} values={s} changesOnly fields={[{ name: "name", label: "School name", required: true, max_length: 160 }, { name: "principal_name", label: "Principal", half: true }, { name: "affiliation_no", label: "Affiliation number", half: true }, { name: "udise_code", label: "UDISE code", half: true, max_length: 20 }, { name: "email", label: "Office email", kind: "email" }, { name: "phone", label: "Office phone", kind: "phone" }, { name: "website", label: "Website", kind: "url", placeholder: "https://" }, { name: "address", label: "Address", kind: "long_text", max_length: 300 }, { name: "city", label: "City or town", half: true }, { name: "state", label: "State", half: true }, { name: "pincode", label: "PIN code", half: true, max_length: 10 }]} submit="Save changes" onSubmit={(v) => save.mutateAsync(v)} />
              : <Facts items={[["School", s.name], ["Principal", s.principal_name], ["Affiliation number", s.affiliation_no], ["UDISE code", s.udise_code], ["Email", s.email], ["Phone", s.phone], ["Address", [s.address, s.city, s.state, s.pincode].filter(Boolean).join(", ")]]} />}
          </Sheet>
          <Branding school={s} canWrite={write} allowed={has("white_label")} onSave={(v) => save.mutate(v)} />
        </>
      )}
    </Load>
  );
}

function Branding({ school, canWrite, allowed, onSave }: { school: Row; canWrite: boolean; allowed: boolean; onSave: (v: Row) => void }) {
  const { data: logo } = useStoredUrl(school.logo_file_id);
  const [color, setColor] = useState<string>(school.brand_color);
  return (
    <Sheet title="Logo and colour" intro="Used in the app and on every receipt, certificate and report card." className="max-w-3xl">
      <div className="flex flex-wrap items-center gap-5 px-4 pt-1 pb-5">
        {logo ? <img src={logo} alt="School logo" className="size-20 rounded-md border border-line bg-white object-contain" /> : <span aria-hidden className="flex size-20 items-center justify-center rounded-md bg-brand text-3xl font-semibold text-(--on-school,#fff)">{school.name[0]}</span>}
        {canWrite && allowed && <div className="space-y-2"><FilePick kind="branding" accept="image/png,image/jpeg,image/webp" label={logo ? "Change logo" : "Add a logo"} onUploaded={(file) => onSave({ logo_file_id: file.id })} />{school.logo_file_id && <Button small look="quiet" onClick={() => onSave({ logo_file_id: null })}>Remove</Button>}</div>}
        {canWrite && (allowed ? <div className="flex items-end gap-2"><label><span className="mb-1 block font-medium">Main colour</span><input type="color" className="control !h-10 !w-20 !p-1" value={color} onChange={(event) => setColor(event.target.value)} /></label><Button disabled={color.toLowerCase() === school.brand_color.toLowerCase()} onClick={() => onSave({ brand_color: color })}>Use this colour</Button></div> : <p className="max-w-72 text-soft">Your own logo and colour need a plan with school branding. <TextLink to="/app/settings/plan">See plans</TextLink></p>)}
      </div>
      <p className="border-t border-rule px-4 py-3 text-soft">Text on your colour switches between black and white by itself, so it always stays readable.</p>
    </Sheet>
  );
}

const CHANNEL_ROWS: [string, string, string][] = [["email", "Email", "Goes to the local test inbox in this installation."], ["sms", "SMS", "Simulated. Needs a DLT-registered sender and a provider account."], ["whatsapp", "WhatsApp", "Simulated. Needs a WhatsApp Business account and approved templates."], ["push", "Phone notifications", "Simulated. Needs a push service."]];

export function SchoolRules() {
  const { can } = useSession();
  const query = useApi("/school");
  const save = useAction((v: Row) => api.patch("/school/settings", v), { done: "Saved", quiet: true });
  const write = can("school.write");
  return (
    <Load query={query}>
      {({ settings: s }) => (
        <fieldset disabled={!write} className="max-w-3xl space-y-7">
          <Sheet title="Sending messages" intro="Everything always appears in the app. Choose what else may be used."><ul className="px-4 pb-4">{CHANNEL_ROWS.map(([key, label, help]) => <li key={key}><Tick label={label} help={help} checked={s.channels[key]} onChange={(event) => save.mutate({ channels: { ...s.channels, [key]: event.target.checked } })} /></li>)}<li className="mt-2 border-t border-rule pt-2"><Tick label="Circulars need approval before they are sent" checked={s.circulars_need_approval} onChange={(event) => save.mutate({ circulars_need_approval: event.target.checked })} /></li></ul></Sheet>
          <Sheet title="Late fees"><Form key={JSON.stringify(s.late_fee)} values={s.late_fee} fields={[{ name: "enabled", label: "Charge a late fee", kind: "boolean" }, { name: "grace_days", label: "Days after the due date", kind: "integer", min: 0, max: 90, required: true }, { name: "method", label: "How", kind: "choice", required: true, choices: [["fixed", "One fixed amount"], ["per_day", "An amount for each day"], ["percent", "A share of what is due"]] }, { name: "amount_paise", label: "Amount", kind: "money", required: true, when: (v) => v.method !== "percent" }, { name: "percent", label: "Percent", kind: "integer", min: 0, max: 100, required: true, when: (v) => v.method === "percent" }, { name: "cap_paise", label: "Never more than", kind: "money", required: true }]} submit="Save late fee rules" onSubmit={(v) => save.mutateAsync({ late_fee: { ...s.late_fee, ...v } })} /></Sheet>
          <Sheet title="Library"><Form key={JSON.stringify(s.library)} values={s.library} fields={[["student_days", "Loan for students, days"], ["staff_days", "Loan for staff, days"], ["student_limit", "Books at once, students"], ["staff_limit", "Books at once, staff"], ["renewals", "Renewals allowed"]].map(([name, label]) => ({ name, label, kind: "integer" as const, min: 0, max: 365, required: true })).concat([{ name: "fine_per_day_paise", label: "Fine for each late day", kind: "money", required: true } as never])} submit="Save library rules" onSubmit={(v) => save.mutateAsync({ library: v })} /></Sheet>
          <Sheet title="Attendance and reminders"><Form key={`${s.attendance_edit_days}${s.working_weekdays}${s.fee_reminder_days}`} values={{ ...s, fee_reminder_days: s.fee_reminder_days.join(", "), working_weekdays: s.working_weekdays.map(String) }} fields={[{ name: "working_weekdays", label: "Working days", kind: "checks", required: true, choices: WEEKDAYS }, { name: "attendance_edit_days", label: "Days a register can be changed", kind: "integer", min: 0, max: 30, required: true, help: "After that, a correction needs approval." }, { name: "fee_reminder_days", label: "Fee reminders, days from the due date", required: true, half: true, help: "Minus means before. -5, 0, 7 sends three reminders." }]} submit="Save" onSubmit={(v) => save.mutateAsync({ ...v, fee_reminder_days: String(v.fee_reminder_days).split(",").map((n) => Number(n.trim())).filter((n) => Number.isInteger(n)) })} /></Sheet>
        </fieldset>
      )}
    </Load>
  );
}

// People and access -----------------------------------------------------------------------------------------------------

export function PeopleAccess() {
  const { can } = useSession();
  const { membership_id } = useMe();
  const [filters, set] = useFilters({ q: "", role_id: "", status: "", page: "1" });
  const query = useApi<Paged>("/users", filters, { keep: true });
  const roles = useApi<Row[]>("/roles").data ?? [];
  const [inviting, setInviting] = useState(false);
  const [editing, setEditing] = useState<Row | null>(null);
  const [login, setLogin] = useState<Row | null>(null);
  const confirm = useConfirm();
  const invite = useAction((v: Row) => api.post("/users/invite", v), { done: "Invitation sent", onDone: () => setInviting(false), quiet: true });
  const change = useAction((v: Row) => api.put(`/users/${editing?.id}/roles`, v), { done: "Roles changed", onDone: () => setEditing(null), quiet: true });
  const access = useAction(({ id, active }: Row) => api.put(`/users/${id}/access`, { active }), { done: (_, v) => (v.active ? "Access restored" : "Access removed. They have been signed out.") });
  const write = can("users.write");
  const staffRoles = roles.filter((r) => !["parent", "student"].includes(r.portal)).map((r) => [r.id, r.name] as [string, string]);
  return (
    <Sheet title="People who can sign in" actions={write && <Button small look="primary" icon={<Plus size={14} weight="bold" />} onClick={() => setInviting(true)}>Invite someone</Button>}>
      <Toolbar><SearchBox className="min-w-44 flex-1 sm:max-w-xs" label="Name, email or ID" value={filters.q} onChange={(q) => set({ q })} /><Select aria-label="Role" className="!w-auto" empty="Every role" choices={roles.map((r) => [r.id, `${r.name} (${r.people})`])} value={filters.role_id} onChange={(event) => set({ role_id: event.target.value })} /><Select aria-label="Status" className="!w-auto" empty="Any status" choices={["active", "invited", "suspended"]} value={filters.status} onChange={(event) => set({ status: event.target.value })} /></Toolbar>
      <DataTable label="People" rows={query.data?.items} error={query.error} columns={[{ key: "full_name", label: "Name", render: (u) => <Person name={u.full_name} detail={u.email ?? u.username} /> }, { key: "roles", label: "Roles", render: (u) => u.roles.map((r: Row) => r.name).join(", ") }, { key: "last_login_at", label: "Last signed in", minor: true, render: (u) => (u.last_login_at ? ago(u.last_login_at) : "Never") }, { key: "status", label: "Status", render: (u) => <Status value={u.status} /> }]}
        actions={write ? (u) => (u.id === membership_id ? <Tag>You</Tag> : <Menu label={`Actions for ${u.full_name}`} items={[{ label: "Change roles", onSelect: () => setEditing(u) }, u.status !== "suspended" && { label: "Remove access", danger: true, onSelect: async () => (await confirm({ title: `Remove access for ${u.full_name}?`, body: "They are signed out straight away. Their records stay.", action: "Remove access", danger: true })) && access.mutate({ id: u.id, active: false }) }, u.status === "suspended" && { label: "Restore access", onSelect: () => access.mutate({ id: u.id, active: true }) }]} />) : undefined} empty={<Empty title="Nobody matches" />} />
      {query.data && query.data.total > 0 && <Pager page={query.data.page} pages={query.data.pages} total={query.data.total} onPage={(page) => set({ page: String(page) })} noun="account" />}
      <Drawer open={inviting} onClose={() => setInviting(false)} title="Invite someone"><Form fields={[{ name: "name", label: "Name", required: true }, { name: "email", label: "Email", kind: "email", required: true, help: "They choose their own password from the link we send." }, { name: "role_ids", label: "Roles", kind: "checks", required: true, choices: staffRoles }]} submit="Send invitation" onCancel={() => setInviting(false)} onSubmit={(v) => invite.mutateAsync(v)}><p className="text-soft">For teachers and staff, open their page under Staff and choose “Invite to sign in”. That links the account to their record. Parents and students get theirs from the student's page.</p></Form></Drawer>
      <Drawer open={editing !== null} onClose={() => setEditing(null)} title={`Roles of ${editing?.full_name ?? ""}`}>{editing && <Form values={{ role_ids: editing.roles.map((r: Row) => r.id) }} fields={[{ name: "role_ids", label: "Roles", kind: "checks", required: true, choices: roles.map((r) => [r.id, r.name]) }]} submit="Save roles" onCancel={() => setEditing(null)} onSubmit={(v) => change.mutateAsync(v)} />}</Drawer>
      <NewLogin login={login} onClose={() => setLogin(null)} />
    </Sheet>
  );
}

export function Roles() {
  const { can } = useSession();
  const roles = useApi<Row[]>("/roles");
  const catalogue = useApi("/roles/catalogue");
  const [editing, setEditing] = useState<Row | null>(null);
  const confirm = useConfirm();
  const remove = useAction((id: string) => api.delete(`/roles/${id}`), { done: "Role deleted" });
  const write = can("roles.write");
  return (
    <Sheet title="Roles" intro="A person can hold more than one. They get everything any of their roles allow." actions={write && <Button small look="primary" icon={<Plus size={14} weight="bold" />} onClick={() => setEditing({ name: "", description: "", portal: "staff", scope: "school", permissions: [] })}>New role</Button>}>
      <DataTable label="Roles" rows={roles.data} error={roles.error} onRow={setEditing} columns={[{ key: "name", label: "Role", render: (r) => <span className="font-medium">{r.name}{!r.is_system && <span className="ml-2"><Tag tone="note">Yours</Tag></span>}<span className="block max-w-[60ch] text-xs font-normal text-soft">{r.description}</span></span> }, { key: "scope", label: "Sees", render: (r) => ({ school: "Whole school", assigned: "Own sections", family: "Own family" })[r.scope as "school"] }, { key: "permissions", label: "Permissions", num: true, minor: true, render: (r) => count(r.permissions.length) }, { key: "people", label: "People", num: true }]}
        actions={write ? (r) => <Menu label={`Actions for ${r.name}`} items={[{ label: r.is_system ? "Copy to a new role" : "Edit", onSelect: () => setEditing(r.is_system ? { ...r, id: undefined, name: `${r.name} (copy)`, is_system: false } : r) }, !r.is_system && r.people === 0 && { label: "Delete", danger: true, onSelect: async () => (await confirm({ title: `Delete ${r.name}?`, action: "Delete", danger: true })) && remove.mutate(r.id) }]} /> : undefined} />
      <Drawer wide open={editing !== null} onClose={() => setEditing(null)} title={editing?.id ? editing.name : "New role"}>{editing && catalogue.data && <RoleEditor role={editing} catalogue={catalogue.data} canWrite={write && !editing.is_system} onDone={() => setEditing(null)} />}</Drawer>
    </Sheet>
  );
}

function RoleEditor({ role, catalogue, canWrite, onDone }: { role: Row; catalogue: Row; canWrite: boolean; onDone: () => void }) {
  const [draft, setDraft] = useState<Row>({ name: role.name, description: role.description, portal: role.portal, scope: role.scope, permissions: role.permissions });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useAction(() => (role.id ? api.put(`/roles/${role.id}`, draft) : api.post("/roles", draft)), { done: "Role saved", onDone, quiet: true });
  const toggle = (permission: string, on: boolean) => setDraft({ ...draft, permissions: on ? [...draft.permissions, permission] : draft.permissions.filter((p: string) => p !== permission) });
  return (
    <div className="space-y-5 px-5 pb-24">
      {role.is_system && <Notice>This role comes with Satrika and can't be changed. Copy it to make your own.</Notice>}
      <fieldset disabled={!canWrite} className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" error={errors.name}>{(ids) => <Input {...ids} value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />}</Field>
        <Field label="Opens on" help="The home page this person sees first.">{(ids) => <Select {...ids} choices={catalogue.portals.filter((p: string) => !["parent", "student"].includes(p))} value={draft.portal} onChange={(event) => setDraft({ ...draft, portal: event.target.value })} />}</Field>
        <Field label="Description" required={false} className="sm:col-span-2">{(ids) => <Input {...ids} value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} />}</Field>
        <Field label="Sees">{(ids) => <Select {...ids} choices={[["school", "The whole school"], ["assigned", "Only sections they teach"]]} value={draft.scope} onChange={(event) => setDraft({ ...draft, scope: event.target.value })} />}</Field>
      </fieldset>
      {errors.permissions && <p role="alert" className="font-medium text-bad">{errors.permissions}</p>}
      <table className="grid-table" aria-label="Permissions"><thead><tr><th>Area</th><th>May</th></tr></thead><tbody>{catalogue.modules.map((m: Row) => <tr key={m.key}><td className="w-44 align-top !pt-3 font-medium">{m.label}{!m.available && <span className="block text-xs font-normal text-soft">Needs the {m.feature_label} feature</span>}</td><td><div className="flex flex-wrap gap-x-5">{m.actions.map((a: Row) => <Tick key={a.permission} label={<>{a.label}{catalogue.confidential.includes(a.permission) && <span className="ml-1.5"><Tag tone="warn">Confidential</Tag></span>}</>} disabled={!canWrite} checked={draft.permissions.includes(a.permission)} onChange={(event) => toggle(a.permission, event.target.checked)} />)}</div></td></tr>)}</tbody></table>
      {canWrite && <div className="fixed right-0 bottom-0 flex w-full items-center justify-end gap-2 border-t border-line bg-paper px-5 py-3 sm:max-w-3xl"><span className="mr-auto text-soft">{plural(draft.permissions.length, "permission")}</span><Button onClick={onDone}>Cancel</Button><Button look="primary" busy={save.isPending} disabled={!draft.name.trim() || !draft.permissions.length} onClick={() => save.mutateAsync().catch((e) => setErrors(e.fields ?? {}))}>Save role</Button></div>}
    </div>
  );
}

export const Campuses = () => <Sheet title="Campuses"><Register resource="campuses" /></Sheet>;

// Audit and privacy --------------------------------------------------------------------------------------------------------

export function AuditLog() {
  const [filters, set] = useFilters({ q: "", page: "1" });
  const query = useApi<Paged>("/audit", filters, { keep: true });
  const [open, setOpen] = useState<Row | null>(null);
  return (
    <Sheet title="Audit log" intro="Who did what, and when. Entries can't be edited or deleted, even by Satrika's own application.">
      <Toolbar><SearchBox className="min-w-44 flex-1 sm:max-w-xs" label="Person or action" value={filters.q} onChange={(q) => set({ q })} /></Toolbar>
      <DataTable label="Audit log" rows={query.data?.items} error={query.error} onRow={setOpen} columns={[{ key: "summary", label: "What happened", render: (a) => a.summary || words(a.action.replace(".", " ")) }, { key: "actor", label: "Who", render: (a) => a.actor || "Satrika" }, { key: "created_at", label: "When", render: (a) => dateTime(a.created_at) }]} empty={<Empty title="Nothing matches" />} />
      {query.data && query.data.total > 0 && <Pager page={query.data.page} pages={query.data.pages} total={query.data.total} onPage={(page) => set({ page: String(page) })} noun="entry" />}
      <Drawer open={open !== null} onClose={() => setOpen(null)} title="Audit entry">{open && <><Facts columns={1} items={[["What", open.summary], ["Who", open.actor || "Satrika"], ["When", dateTime(open.created_at)], ["Action", open.action], ["Record", `${open.entity} ${open.entity_id ?? ""}`], ["Address", open.ip]]} />{Object.keys(open.changes ?? {}).length > 0 && <table className="grid-table" aria-label="Changes"><thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead><tbody>{Object.entries(open.changes).map(([key, value]) => <tr key={key}><td>{words(key)}</td>{(Array.isArray(value) ? value : ["", value]).slice(0, 2).map((v, i) => <td key={i} className="break-all">{v === null || v === "" ? "–" : typeof v === "object" ? JSON.stringify(v) : String(v)}</td>)}</tr>)}</tbody></table>}</>}</Drawer>
    </Sheet>
  );
}

const PURPOSES: Record<string, string> = { admission_and_education: "Admission and education", photographs: "Photographs", transport_tracking: "Bus tracking", apaar: "APAAR ID", third_party_messages: "Messages through other providers" };

export function Privacy() {
  const { can } = useSession();
  const requests = useApi<Row[]>("/privacy/requests");
  const consents = useApi("/privacy/consents");
  const [answering, setAnswering] = useState<Row | null>(null);
  const [erasing, setErasing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const answer = useAction((v: Row) => api.post(`/privacy/requests/${answering?.id}/answer`, v), { done: "Answer sent to the family", onDone: () => setAnswering(null), quiet: true });
  const erase = useAction(({ student_id, reason }: Row) => api.post(`/privacy/students/${student_id}/erase`, { reason }), { done: "Personal details erased", onDone: () => setErasing(false), quiet: true });
  const write = can("privacy.write");
  return (
    <>
      <Notice>These tools help your school answer families and record consent. They don't by themselves make the school compliant with the DPDP Act or its rules. Ask a qualified adviser.</Notice>
      <Sheet title="Requests from families"><DataTable label="Privacy requests" rows={requests.data} error={requests.error} columns={[{ key: "kind", label: "Request", render: (r) => <span className="font-medium">{({ access: "See the data held", correction: "Correct something", erasure: "Erase data", withdraw_consent: "Withdraw consent" })[r.kind as "access"]}<span className="block text-xs font-normal text-soft">{r.details}</span></span> }, { key: "student", label: "Student" }, { key: "due_on", label: "Answer by", render: (r) => <span className={cx(r.is_overdue && "font-medium text-bad")}>{date(r.due_on)}</span> }, { key: "status", label: "Status", render: (r) => <Status value={r.status} /> }]} actions={write ? (r) => (["open", "in_progress"].includes(r.status) ? <Button small look="primary" onClick={() => setAnswering(r)}>Answer</Button> : null) : undefined} empty={<Empty title="No requests">Parents can ask to see, correct or erase data from their portal.</Empty>} /></Sheet>
      <Sheet title="Consent on record">
        <Load query={consents} rows={3}>{(c) => <><Figures items={Object.keys(PURPOSES).map((p) => { const given = c.counts.find((r: Row) => r.purpose === p && r.given)?.students ?? 0; const refused = c.counts.find((r: Row) => r.purpose === p && !r.given)?.students ?? 0; return { label: PURPOSES[p], value: count(given), detail: refused ? `${refused} said no` : undefined }; })} />{c.missing_total > 0 && <p className="border-t border-rule px-4 py-3"><span className="font-medium text-bad">{plural(c.missing_total, "student")} without admission consent.</span> {c.missing.slice(0, 6).map((m: Row, i: number) => <span key={m.id}>{i > 0 && ", "}<TextLink to={`/app/students/${m.id}`}>{m.name}</TextLink></span>)}</p>}</>}</Load>
      </Sheet>
      {write && <Sheet title="One student's data"><div className="flex flex-wrap gap-2 px-4 pb-4"><Button onClick={() => setExporting(true)}>Save a copy</Button><Button onClick={() => setErasing(true)}>Erase after leaving</Button></div></Sheet>}
      <Modal open={answering !== null} onClose={() => setAnswering(null)} title="Answer the request"><Form fields={[{ name: "status", label: "Outcome", kind: "choice", required: true, choices: [["in_progress", "Working on it"], ["completed", "Done"], ["declined", "Can't be done"]] }, { name: "response", label: "Reply to the family", kind: "long_text", max_length: 2000 }]} submit="Send answer" onCancel={() => setAnswering(null)} onSubmit={(v) => answer.mutateAsync(v)} /></Modal>
      <Modal open={exporting} onClose={() => setExporting(false)} title="Save a copy of a student's data"><Form fields={[{ name: "student_id", label: "Student", kind: "reference", reference: "students", required: true }]} submit="Download" onCancel={() => setExporting(false)} onSubmit={async (v) => { await openFile(`/privacy/students/${v.student_id}/export`); setExporting(false); }}><p className="text-soft">Counselling notes are listed but not included. A counsellor must review them first.</p></Form></Modal>
      <Modal open={erasing} onClose={() => setErasing(false)} title="Erase personal details"><Form danger fields={[{ name: "student_id", label: "Student who has left", kind: "reference", reference: "students", required: true }, { name: "reason", label: "Reason", kind: "long_text", required: true }]} submit="Erase for good" onCancel={() => setErasing(false)} onSubmit={(v) => erase.mutateAsync(v)}><p className="text-soft">Contact, medical and identity details are removed for good. Marks and fee records stay, because the school must be able to account for them.</p></Form></Modal>
    </>
  );
}

// Plan ----------------------------------------------------------------------------------------------------------------------

export function Plan() {
  const { can, reload } = useSession();
  const query = useApi("/subscription");
  const [cycle, setCycle] = useState<string | null>(null);
  const confirm = useConfirm();
  const write = can("subscription.write");
  const after = { onDone: () => void reload() };
  const change = useAction((v: Row) => api.post<Row>("/subscription/change", v), { done: "Plan updated", ...after });
  const pay = useAction((id: string) => api.post(`/subscription/invoices/${id}/pay`), { done: "Simulated payment recorded", ...after });
  const cancel = useAction(() => api.post("/subscription/cancel"), { done: "Your plan will end on its last day", ...after });
  const resume = useAction(() => api.post("/subscription/resume"), { done: "Your plan will continue", ...after });
  return (
    <Load query={query} rows={7}>
      {(d) => {
        const s = d.subscription;
        const shown = cycle ?? s.cycle;
        const bar = (label: string, used: number, limit: number | null, format: (n: number) => string = count) => <div key={label}><div className="mb-1 flex justify-between gap-3"><span>{label}</span><span className="tabular-nums text-soft">{format(used)} of {limit === null ? "unlimited" : format(limit)}</span></div>{limit !== null && <Meter label={`${label} used`} value={(used / limit) * 100} tone={used / limit > 0.9 ? "bad" : "good"} />}</div>;
        return (
          <>
            <Sheet title={`${d.plan.name} plan`} actions={<Status value={s.status} />}>
              <Facts columns={3} items={[["Price", `${money(s.price_paise)} a ${s.cycle === "annual" ? "year" : "month"}`], [s.cancel_at_period_end ? "Ends on" : "Renews on", date(s.period_end)], ["Next plan", d.next_plan ? `${d.next_plan.name}, from ${date(s.period_end)}` : "No change planned"]]} />
              <div className="grid gap-x-10 gap-y-4 border-t border-rule px-4 py-4 sm:grid-cols-3">{bar("Students", d.usage.students, d.plan.student_limit)}{bar("Staff", d.usage.staff, d.plan.staff_limit)}{bar("Files", d.usage.storage_bytes, d.plan.storage_mb === null ? null : d.plan.storage_mb * 1024 ** 2, size)}</div>
              {write && <div className="border-t border-rule px-4 py-3">{s.cancel_at_period_end ? <Button onClick={() => resume.mutate()}>Keep my plan</Button> : <Button look="quiet" onClick={async () => (await confirm({ title: "Cancel your plan?", body: `Everything works until ${date(s.period_end)}. After that the school can read and export its data for a while, but not add to it.`, action: "Cancel plan", danger: true })) && cancel.mutate()}>Cancel plan</Button>}</div>}
            </Sheet>
            <Sheet title="Plans" actions={<div role="group" aria-label="Billing" className="flex gap-1">{["monthly", "annual"].map((c) => <Button key={c} small look={shown === c ? "primary" : "quiet"} aria-pressed={shown === c} onClick={() => setCycle(c)}>{words(c)}</Button>)}</div>}>
              <PlanTable plans={d.plans} names={d.feature_names} cycle={shown} action={(p) => (p.id === d.plan.id && shown === s.cycle ? <Tag tone="good">Your plan</Tag> : write ? <Button small busy={change.isPending} onClick={async () => (await confirm({ title: `Change to ${p.name}, ${shown}?`, body: p.monthly_paise > d.plan.monthly_paise ? "The change is immediate. You are billed the difference for the days left." : `It starts on ${date(s.period_end)}, when the current period ends.`, action: "Change plan" })) && change.mutate({ plan_id: p.id, cycle: shown })}>Choose</Button> : null)} />
            </Sheet>
            <Sheet title="Invoices"><DataTable label="Invoices" rows={d.invoices} columns={[{ key: "number", label: "Invoice", render: (i) => <span>{i.number}<span className="block text-xs text-soft">{i.description}</span></span> }, { key: "issued_on", label: "Date", render: (i) => date(i.issued_on) }, { key: "amount_paise", label: "Amount", num: true, render: (i) => money(i.amount_paise) }, { key: "status", label: "Status", render: (i) => <Status value={i.status} /> }]} actions={write ? (i) => (i.status === "due" ? <Button small look="primary" onClick={async () => (await confirm({ title: `Record a simulated payment of ${money(i.amount_paise)}?`, body: "No payment provider is connected to this installation. No money moves.", action: "Simulate payment" })) && pay.mutate(i.id)}>Pay (simulated)</Button> : null) : undefined} empty="No invoices yet" /></Sheet>
          </>
        );
      }}
    </Load>
  );
}

/** Plans compared line by line. Prices always come from the server. */
export function PlanTable({ plans, names, cycle, action }: { plans: Row[]; names?: Record<string, string>; cycle: string; action?: (plan: Row) => ReactNode }) {
  const all = names ? Object.keys(names) : [...new Set(plans.flatMap((p) => p.features as string[]))];
  const limit = (n: number | null, unit = "") => (n === null ? "Unlimited" : `${count(n)}${unit}`);
  return (
    <div className="overflow-x-auto">
      <table className="grid-table min-w-[640px]" aria-label="Plans">
        <thead><tr><th><span className="sr-only">Feature</span></th>{plans.map((p) => <th key={p.code} className="!text-ink"><span className="block text-lg">{p.name}</span><span className="block text-xl font-semibold tabular-nums">{money(cycle === "annual" ? p.annual_paise : p.monthly_paise)}</span><span className="block font-normal text-soft">a {cycle === "annual" ? "year" : "month"}</span>{action && <span className="mt-2 block">{action(p)}</span>}</th>)}</tr></thead>
        <tbody>
          <tr><td>Students</td>{plans.map((p) => <td key={p.code}>{limit(p.student_limit)}</td>)}</tr><tr><td>Staff accounts</td>{plans.map((p) => <td key={p.code}>{limit(p.staff_limit)}</td>)}</tr><tr><td>File storage</td>{plans.map((p) => <td key={p.code}>{p.storage_mb === null ? "Unlimited" : size(p.storage_mb * 1024 ** 2)}</td>)}</tr>
          {all.map((f) => <tr key={f}><td>{names?.[f] ?? f}</td>{plans.map((p) => <td key={p.code}>{p.features.includes(f) ? <Check aria-label="Included" size={18} weight="bold" className="text-good" /> : <span className="text-faint"><span aria-hidden>–</span><span className="sr-only">Not included</span></span>}</td>)}</tr>)}
        </tbody>
      </table>
    </div>
  );
}

// Support ----------------------------------------------------------------------------------------------------------------------

export function Support() {
  const query = useApi<Row[]>("/support/tickets");
  const [asking, setAsking] = useState(false);
  const ask = useAction((v: Row) => api.post("/support/tickets", v), { done: "Sent to Satrika support", onDone: () => setAsking(false), quiet: true });
  return (
    <Page title="Help and support" intro="Questions about using Satrika. For complaints from families, use Complaints." actions={<Button look="primary" onClick={() => setAsking(true)}>Ask for help</Button>}>
      <Sheet><DataTable label="Your questions" rows={query.data} error={query.error} to={(t) => `/app/support/${t.id}`} columns={[{ key: "subject", label: "Question", render: (t) => <span className="font-medium">{t.subject}<span className="block text-xs font-normal text-soft">{t.number}</span></span> }, { key: "priority", label: "Priority", minor: true, render: (t) => words(t.priority) }, { key: "last_reply_at", label: "Last reply", render: (t) => (t.last_reply_at ? ago(t.last_reply_at) : "–") }, { key: "status", label: "Status", render: (t) => <Status value={t.status} /> }]} empty={<Empty title="No questions yet" />} /></Sheet>
      <Drawer open={asking} onClose={() => setAsking(false)} title="Ask for help"><Form fields={[{ name: "subject", label: "Subject", required: true, max_length: 160 }, { name: "category", label: "About", kind: "choice", required: true, default: "question", choices: ["question", "problem", "billing", "request"] }, { name: "priority", label: "Priority", kind: "choice", required: true, default: "normal", choices: ["low", "normal", "high", "urgent"] }, { name: "body", label: "What do you need?", kind: "long_text", required: true, help: "Please don't include students' personal details." }]} submit="Send" onCancel={() => setAsking(false)} onSubmit={(v) => ask.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

export function SupportTicket() {
  const { id = "" } = useParams();
  return <TicketThread path={`/support/tickets/${id}`} back={{ to: "/app/support", label: "Help and support" }} />;
}

/** One support conversation. The platform's own staff use the same view, with a few more controls. */
export function TicketThread({ path, back, staff }: { path: string; back: { to: string; label: string }; staff?: boolean }) {
  const query = useApi(path);
  const [key, setKey] = useState(0);
  const reply = useAction((v: Row) => api.post(`${path}/reply`, v), { done: "Reply sent", onDone: () => setKey(key + 1), quiet: true });
  return (
    <Load query={query} rows={6}>
      {(t) => (
        <Page title={t.subject} back={back} intro={<span className="flex flex-wrap items-center gap-3">{t.number}{t.school && <span>{t.school}</span>}<Status value={t.status} /></span>}>
          <Sheet>
            <ol className="divide-y divide-rule">{t.messages.map((m: Row) => <li key={m.id} className={cx("px-4 py-3.5", m.is_internal && "bg-warn-wash")}><p className="flex flex-wrap justify-between gap-2 text-xs text-soft"><span className="font-medium text-ink">{m.author_name}{m.from_platform && " (Satrika)"}{m.is_internal && ", internal note"}</span>{dateTime(m.created_at)}</p><p className="mt-1 max-w-[75ch] whitespace-pre-line">{m.body}</p></li>)}</ol>
            {t.status !== "closed" && <div className="border-t border-rule pt-4"><Form key={key} fields={[{ name: "body", label: "Reply", kind: "long_text", required: true }, ...(staff ? [{ name: "status", label: "Then set to", kind: "choice" as const, choices: ["open", "waiting", "resolved", "closed"] }, { name: "is_internal", label: "Internal note, not shown to the school", kind: "boolean" as const }] : [])]} submit="Send reply" onSubmit={(v) => reply.mutateAsync(v)} /></div>}
          </Sheet>
        </Page>
      )}
    </Load>
  );
}

