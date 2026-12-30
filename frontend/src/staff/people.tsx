import { useState } from "react";
import { useParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { count, date, plural, today, words } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Facts, Load, Meter, Person, Status, TextLink } from "../ui/basic";
import { Drawer } from "../ui/feedback";
import { type FieldSpec, FilePick, Form, Select } from "../ui/form";
import { PencilSimple } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { useNavigate } from "react-router";
import { Attachments } from "./attachments";
import { Register, toSpec, useMeta } from "./register";

export default function Staff() {
  const { can } = useSession();
  const navigate = useNavigate();
  const [invite, setInvite] = useState<Row | null>(null);
  return (
    <Page title="Staff" intro="Everyone who works at the school, teaching and non-teaching.">
      <Tabbed tabs={[
        { key: "people", label: "People", content: () => (
          <Register
            resource="employees" columns={["full_name", "designation_id", "department_id", "phone", "joined_on", "status"]}
            show={{ full_name: (e) => <Person name={e.full_name} detail={e.employee_no} fileId={e.photo_file_id} /> }}
            hide={["photo_file_id"]} onRow={(e) => navigate(`/app/staff/${e.id}`)}
            rowActions={(e) => (can("users.write") && !e.user_id ? [{ label: "Invite to sign in", onSelect: () => setInvite(e) }] : [])}
          />
        ) },
        { key: "departments", label: "Departments", content: () => <Register resource="departments" /> },
        { key: "designations", label: "Job titles", content: () => <Register resource="designations" /> },
        { key: "events", label: "Employment history", hidden: !can("hr.write"), content: () => <Register resource="employment_events" addLabel="Record an event" /> },
      ]} />
      <InviteStaff person={invite} onClose={() => setInvite(null)} />
    </Page>
  );
}

export function InviteStaff({ person, onClose }: { person: Row | null; onClose: () => void }) {
  const roles = useApi<Row[]>(person ? "/roles" : null);
  const send = useAction((values: Row) => api.post("/users/invite", { ...values, name: person?.full_name, person: "employee", person_id: person?.id }), { done: "Invitation sent", onDone: onClose, quiet: true });
  const fields: FieldSpec[] = [
    { name: "email", label: "Email", kind: "email", required: true, help: "They get a link that works for seven days." },
    { name: "role_ids", label: "Roles", kind: "checks", required: true, choices: roles.data?.filter((r) => !["parent", "student"].includes(r.portal)).map((r) => [r.id, r.name]) ?? [] },
  ];
  return <Drawer open={person !== null} onClose={onClose} title={`Invite ${person?.full_name ?? ""}`}>{roles.data && <Form fields={fields} values={{ email: person?.email }} submit="Send invitation" onCancel={onClose} onSubmit={(v) => send.mutateAsync(v)} />}</Drawer>;
}

export function StaffPage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const query = useApi(`/employees/${id}/profile`);
  const meta = useMeta("employees");
  const [open, setOpen] = useState<"edit" | "invite" | "event" | null>(null);
  const close = () => setOpen(null);
  const save = useAction((values: Row) => api.patch(`/employees/${id}`, values), { done: "Changes saved", onDone: close, quiet: true });
  const event = useAction((values: Row) => api.post("/employment-events", { ...values, employee_id: id }), { done: "Recorded", onDone: close, quiet: true });
  return (
    <Load query={query} rows={8}>
      {({ employee: e, service_years, teaching, history, leave }) => (
        <Page
          title={e.full_name} back={{ to: "/app/staff", label: "Staff" }}
          intro={<span className="flex flex-wrap items-center gap-3">{e.employee_no}<span>{[e.designation, e.department].filter(Boolean).join(", ")}</span>{e.status !== "active" && <Status value={e.status} />}</span>}
          actions={can("hr.write") && <>
            <Button icon={<PencilSimple size={17} />} onClick={() => setOpen("edit")}>Edit</Button>
            <Menu trigger={(show) => <Button onClick={show}>More</Button>} items={[{ label: "Record an event", onSelect: () => setOpen("event") }, can("users.write") && !e.user_id && { label: "Invite to sign in", onSelect: () => setOpen("invite") }]} />
          </>}
          aside={<>
            <Sheet><div className="px-4 py-4"><Person name={e.full_name} fileId={e.photo_file_id} size={64} detail={plural(service_years, "year") + " of service"} /></div>{can("hr.write") && <div className="px-4 pb-4"><FilePick kind="staff" accept="image/*" label={e.photo_file_id ? "Change photo" : "Add a photo"} onUploaded={(file) => save.mutate({ photo_file_id: file.id })} /></div>}</Sheet>
            <Sheet title="Leave this year"><ul className="space-y-3 px-4 pb-4">{leave.map((l: Row) => <li key={l.leave_type_id}><div className="mb-1 flex justify-between"><span>{l.name}</span><span className="text-soft tabular-nums">{l.is_paid ? `${count(l.left)} of ${count(l.allowed)} left` : `${count(l.used)} used`}</span></div>{l.allowed > 0 && <Meter label={`${l.name} used`} value={(l.used / l.allowed) * 100} />}</li>)}</ul></Sheet>
          </>}
        >
          <Tabbed tabs={[
            { key: "details", label: "Details", content: <Facts columns={3} items={[["Joined on", date(e.joined_on)], ["Contract", words(e.employment_type)], ["Qualification", e.qualification], ["Experience", e.experience_years ? plural(e.experience_years, "year") : null], ["Phone", e.phone], ["Email", e.email], ["Date of birth", date(e.date_of_birth)], ["Emergency contact", e.emergency_contact], ["Address", e.address], ["Bank", e.bank_name ? `${e.bank_name}, ending ${e.bank_last4}` : null], ["Signs in to Satrika", e.user_id ? "Yes" : "No"], ...(e.left_on ? [["Left on", date(e.left_on)] as [string, string]] : [])]} /> },
            { key: "teaching", label: "Teaching", count: teaching.length, hidden: !e.is_teaching, content: <DataTable label="Teaching" keyOf={(t) => t.section + t.subject} rows={teaching} columns={[{ key: "section", label: "Section" }, { key: "subject", label: "Subject" }]} empty="No subjects assigned yet" /> },
            { key: "documents", label: "Documents", content: () => <Attachments entity="employees" id={id} kind="staff" canWrite={can("hr.write")} labels={["Appointment letter", "Qualification certificate", "Experience letter", "Police verification", "Identity proof"]} /> },
            { key: "history", label: "History", content: <DataTable label="Employment history" rows={history} columns={[{ key: "kind", label: "Event", render: (h) => words(h.kind) }, { key: "happened_on", label: "Date", render: (h) => date(h.happened_on) }, { key: "details", label: "Details" }]} /> },
          ]} />
          <Drawer open={open === "edit"} onClose={close} title={`Edit ${e.full_name}`}>{meta && <Form values={e} changesOnly fields={meta.fields.filter((f) => f.editable && f.kind !== "id").map(toSpec).filter((f) => f.name !== "photo_file_id")} submit="Save changes" onCancel={close} onSubmit={(v) => save.mutateAsync(v)} />}</Drawer>
          <Drawer open={open === "event"} onClose={close} title="Record an event"><Form fields={[{ name: "kind", label: "Event", kind: "choice", required: true, choices: ["confirmed", "promoted", "transferred", "salary_revised", "left"] }, { name: "happened_on", label: "Date", kind: "date", required: true, default: today() }, { name: "details", label: "Details", kind: "long_text" }]} submit="Record" onCancel={close} onSubmit={(v) => event.mutateAsync(v)} /></Drawer>
          <InviteStaff person={open === "invite" ? e : null} onClose={close} />
        </Page>
      )}
    </Load>
  );
}

const STAFF_MARKS: [string, string][] = [["present", "Present"], ["absent", "Absent"], ["late", "Late"], ["half_day", "Half day"], ["leave", "On leave"]];

export function StaffAttendance() {
  const { can } = useSession();
  const [month, setMonth] = useState(today().slice(0, 7));
  return (
    <Page title="Staff attendance">
      <Tabbed tabs={[
        { key: "day", label: "Daily register", content: () => <DayRegister canWrite={can("hr.attendance")} /> },
        { key: "month", label: "Month", content: () => (
          <>
            <Toolbar><label className="flex items-center gap-2">Month <input type="month" className="control !w-auto" value={month} max={today().slice(0, 7)} onChange={(event) => setMonth(event.target.value)} /></label></Toolbar>
            <MonthSummary month={month} />
          </>
        ) },
      ]} />
    </Page>
  );
}

function DayRegister({ canWrite }: { canWrite: boolean }) {
  const [on, setOn] = useState(today());
  const query = useApi("/staff-attendance", { on });
  const [edits, setEdits] = useState<Record<string, Row>>({});
  const save = useAction((rows: Row[]) => api.post("/staff-attendance", { date: on, rows }), { done: "Staff attendance saved", onDone: () => setEdits({}) });
  const rows: Row[] = Array.isArray(query.data) ? query.data : (query.data?.rows ?? query.data?.staff ?? []);
  const of = (r: Row) => ({ status: "present", check_in: null, check_out: null, note: "", ...Object.fromEntries(Object.entries(r).filter(([k, v]) => ["status", "check_in", "check_out", "note"].includes(k) && v)), ...edits[r.employee_id ?? r.id] });
  const set = (id: string, change: Row) => setEdits({ ...edits, [id]: { ...edits[id], ...change } });
  return (
    <>
      <Toolbar>
        <label className="flex items-center gap-2">Date <input type="date" className="control !w-auto" value={on} max={today()} onChange={(event) => { setOn(event.target.value); setEdits({}); }} /></label>
        {canWrite && <Button look="primary" className="ml-auto" busy={save.isPending} onClick={() => save.mutate(rows.map((r) => { const v = of(r); return { employee_id: r.employee_id ?? r.id, status: v.status, check_in: v.check_in || null, check_out: v.check_out || null, note: v.note }; }))}>Save the register</Button>}
      </Toolbar>
      <Load query={query}>
        {() => (
          <DataTable label="Staff register" rows={rows} keyOf={(r) => r.employee_id ?? r.id} empty={<Empty title="No staff yet" />} columns={[
            { key: "name", label: "Name", render: (r) => <TextLink to={`/app/staff/${r.employee_id ?? r.id}`}>{r.full_name ?? r.name}</TextLink> },
            { key: "status", label: "Status", render: (r) => (canWrite ? <Select aria-label={`Status of ${r.full_name ?? r.name}`} choices={STAFF_MARKS} value={of(r).status} onChange={(event) => set(r.employee_id ?? r.id, { status: event.target.value })} /> : <Status value={r.status} />) },
            { key: "check_in", label: "In", render: (r) => <input type="time" aria-label={`Time in for ${r.full_name ?? r.name}`} className="control !w-auto" disabled={!canWrite} value={(of(r).check_in ?? "").slice(0, 5)} onChange={(event) => set(r.employee_id ?? r.id, { check_in: event.target.value })} /> },
            { key: "check_out", label: "Out", render: (r) => <input type="time" aria-label={`Time out for ${r.full_name ?? r.name}`} className="control !w-auto" disabled={!canWrite} value={(of(r).check_out ?? "").slice(0, 5)} onChange={(event) => set(r.employee_id ?? r.id, { check_out: event.target.value })} /> },
          ]} />
        )}
      </Load>
    </>
  );
}

function MonthSummary({ month }: { month: string }) {
  const query = useApi<Row[]>("/staff-attendance/month", { month: `${month}-01` });
  return (
    <Load query={query}>
      {(rows) => <DataTable label="Month summary" rows={rows} keyOf={(r) => r.employee_id ?? r.id} to={(r) => `/app/staff/${r.employee_id ?? r.id}`} columns={[{ key: "name", label: "Name", render: (r) => r.full_name ?? r.name }, ...STAFF_MARKS.map(([key, label]) => ({ key, label, num: true, render: (r: Row) => count(r[key] ?? 0) }))]} empty="Nothing marked in this month" />}
    </Load>
  );
}

