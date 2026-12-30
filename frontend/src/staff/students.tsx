import { type ReactNode, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { type Paged, type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, money, percent, plural, time, today, words } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Facts, Figures, IconButton, LinkButton, Load, Notice, Pager, Person, Status, Tag } from "../ui/basic";
import { TimeChart } from "../ui/charts";
import { Drawer, Modal, useConfirm } from "../ui/feedback";
import { type FieldSpec, FilePick, Form, SearchBox, Select } from "../ui/form";
import { CaretRight, DownloadSimple, IdentificationCard, PencilSimple, Plus, UploadSimple } from "../ui/icons";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Attachments } from "./attachments";
import { AttendanceMonths } from "./attendance-view";
import { ClassSelect, SectionSelect, useStructure } from "./pickers";
import { Importer, Register } from "./register";

const GENDERS = ["female", "male", "other"];
const RELATIONS = ["mother", "father", "grandparent", "sibling", "guardian"];
const BLOOD: [string, string][] = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => [b, b]);

const IDENTITY: FieldSpec[] = [
  { name: "full_name", label: "Full name", required: true, max_length: 120 },
  { name: "gender", label: "Gender", kind: "choice", required: true, choices: GENDERS },
  { name: "date_of_birth", label: "Date of birth", kind: "date", required: true, max: today() },
];
const PROFILE: FieldSpec[] = [
  { name: "blood_group", label: "Blood group", kind: "choice", choices: BLOOD },
  { name: "house", label: "House", half: true, max_length: 40 },
  { name: "phone", label: "Student's phone", kind: "phone" },
  { name: "email", label: "Student's email", kind: "email" },
  { name: "address", label: "Address", kind: "long_text", max_length: 300 },
  { name: "city", label: "City or town", half: true, max_length: 80 },
  { name: "state", label: "State", half: true, max_length: 80 },
  { name: "pincode", label: "PIN code", half: true, max_length: 10 },
  { name: "nationality", label: "Nationality", half: true, max_length: 60 },
  { name: "mother_tongue", label: "Mother tongue", half: true, max_length: 40 },
  { name: "previous_school", label: "Previous school", half: true, max_length: 160 },
  { name: "previous_class", label: "Previous class", half: true, max_length: 40 },
  { name: "pen", label: "PEN", half: true, max_length: 20, help: "Permanent Education Number, from UDISE+." },
  { name: "apaar_id", label: "APAAR ID", half: true, max_length: 20, help: "Only with the parent's consent." },
  { name: "social_category", label: "Social category", kind: "choice", choices: [["general", "General"], ["sc", "SC"], ["st", "ST"], ["obc", "OBC"], ["ews", "EWS"]], help: "Asked for by UDISE+. Leave empty if the family prefers not to say." },
  { name: "is_rte", label: "Admitted under RTE", kind: "boolean" },
  { name: "disability", label: "Support needs", max_length: 200 },
  { name: "medical_notes", label: "Medical notes", kind: "long_text", max_length: 2000, help: "Allergies, medicines, conditions. Only shown to staff who may see them." },
];

export default function Students() {
  const { can } = useSession();
  return (
    <Page title="Students" intro="Everyone on the rolls this year." actions={can("students.write") && <LinkButton to="/app/students/new" look="primary" icon={<Plus size={16} weight="bold" />}>Add a student</LinkButton>}>
      <Tabbed tabs={[
        { key: "list", label: "Students", content: () => <StudentList /> },
        { key: "guardians", label: "Parents and guardians", hidden: !can("students.write"), content: () => <Register resource="guardians" empty="Parents are added from a student's page." /> },
        { key: "promote", label: "Promotion", hidden: !can("students.promote"), content: () => <Promotion /> },
        { key: "udise", label: "UDISE+ check", hidden: !can("students.write"), content: () => <Udise /> },
      ]} />
    </Page>
  );
}

function StudentList() {
  const { can } = useSession();
  const navigate = useNavigate();
  const [filters, set] = useFilters({ q: "", class_id: "", section_id: "", status: "active", sort: "name", page: "1" });
  const [importing, setImporting] = useState(false);
  const list = useApi<Paged>("/students", filters, { keep: true });
  const { q, class_id, section_id, status } = filters;
  const filtered = Boolean(q || class_id || section_id);
  return (
    <>
      <Toolbar>
        <SearchBox className="min-w-48 flex-1 sm:max-w-xs" label="Name, admission no. or phone" value={q} onChange={(value) => set({ q: value })} />
        <ClassSelect value={class_id} onChange={(value) => set({ class_id: value, section_id: "" })} />
        <SectionSelect value={section_id} onChange={(value) => set({ section_id: value, class_id: "", sort: value ? "roll" : "name" })} all="All sections" />
        <Select aria-label="Status" className="!w-auto" choices={[["active", "On the rolls"], ["transferred", "Transferred"], ["withdrawn", "Withdrawn"], ["alumni", "Alumni"], ["all", "Everyone"]]} value={status} onChange={(event) => set({ status: event.target.value })} />
        <span className="ml-auto">
          <Menu label="Import and export" trigger={(open) => <IconButton label="Import and export" icon={<DownloadSimple size={19} />} onClick={open} />} items={[
            { label: "Download as Excel", icon: <DownloadSimple size={17} />, onSelect: () => void openFile("/students/export", { q, class_id, section_id, status }) },
            { label: "Download as CSV", icon: <DownloadSimple size={17} />, onSelect: () => void openFile("/students/export", { q, class_id, section_id, status, format: "csv" }) },
            can("students.write") && { label: "Import from a file", icon: <UploadSimple size={17} />, onSelect: () => setImporting(true) },
          ]} />
        </span>
      </Toolbar>
      <DataTable
        label="Students" rows={list.data?.items} error={list.error} retry={() => void list.refetch()} to={(s) => `/app/students/${s.id}`}
        sort={filters.sort} onSort={(sort) => set({ sort: sort.replace("-", "") })}
        columns={[
          { key: "full_name", label: "Student", sort: "name", render: (s) => <Person name={s.full_name} detail={s.admission_no} fileId={s.photo_file_id} /> },
          { key: "section", label: "Section", render: (s) => s.section ?? <span className="text-soft">Not placed</span> },
          { key: "roll_no", label: "Roll no.", num: true, sort: "roll" },
          { key: "guardian", label: "Main contact", render: (s) => (s.guardian ? <span className="block">{s.guardian}<span className="block text-xs text-soft">{s.guardian_phone}</span></span> : <span className="text-faint">–</span>) },
          { key: "house", label: "House", minor: true },
          ...(status === "active" ? [] : [{ key: "status", label: "Status", minor: true, render: (s: Row) => <Status value={s.status} label={s.status === "active" ? "On the rolls" : undefined} /> }]),
        ]}
        empty={filtered ? <Empty title="No student matches">Try part of the name, or the phone number of a parent.</Empty> : <Empty title="No students yet" action={can("students.write") ? <><Button onClick={() => setImporting(true)}>Import from Excel</Button><Button look="primary" onClick={() => navigate("/app/students/new")}>Add a student</Button></> : undefined}>Import your current list in one go, or add students one at a time.</Empty>}
      />
      {list.data && list.data.total > 0 && <Pager page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={(page) => set({ page: String(page) })} noun="student" />}
      <Drawer open={importing} onClose={() => setImporting(false)} title="Import students">
        <Importer path="/students/import" template="/students/import/template" noun="student" onDone={() => setImporting(false)} columns={[["Full name", 1], ["Gender", 1], ["Date of birth", 1], ["Class", 1], ["Section", 1], ["Admission no.", 0], ["Roll no.", 0], ["Guardian name", 1], ["Guardian phone", 1], ["Relation", 0], ["Address", 0]].map(([label, required]) => ({ label: label as string, required: Boolean(required) }))} />
      </Drawer>
    </>
  );
}

export function NewStudent() {
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const add = useAction((values: Row) => api.post<Row>("/students", values), { done: (s) => `${s.full_name} added`, onDone: (s) => navigate(`/app/students/${s.id}`), quiet: true });
  return (
    <Page title="Add a student" back={{ to: "/app/students", label: "Students" }} intro="Only the first few details are needed now. The rest can be filled in later.">
      <Sheet className="max-w-3xl pt-4">
        <Form
          fields={[
            ...IDENTITY,
            { name: "section_id", label: "Section", kind: "reference", reference: "sections", required: true, default: search.get("section") ?? undefined },
            { name: "roll_no", label: "Roll no.", kind: "integer", min: 1 },
            { name: "admission_no", label: "Admission no.", half: true, help: "Leave empty to use the next number." },
            { name: "admitted_on", label: "Admitted on", kind: "date", default: today() },
            { name: "g_name", label: "Parent or guardian", required: true, half: true, max_length: 120 },
            { name: "g_relation", label: "Relation", kind: "choice", required: true, choices: RELATIONS, default: "mother" },
            { name: "g_phone", label: "Their phone", kind: "phone", required: true, help: "If this number is already on record, the two students are linked as a family." },
            { name: "g_email", label: "Their email", kind: "email" },
            { name: "address", label: "Address", kind: "long_text", max_length: 300 },
          ]}
          submit="Add student"
          onCancel={() => navigate("/app/students")}
          onSubmit={({ g_name, g_relation, g_phone, g_email, ...rest }) => add.mutateAsync({ ...rest, guardians: [{ full_name: g_name, relation: g_relation, phone: g_phone, email: g_email ?? null, is_primary: true }] })}
        />
      </Sheet>
    </Page>
  );
}

export function StudentPage() {
  const { id = "" } = useParams();
  const { can, has } = useSession();
  const query = useApi(`/students/${id}`);
  const trend = useApi<Row[]>(can("exams.read") ? `/analytics/students/${id}` : null);
  const [open, setOpen] = useState<"edit" | "guardian" | "section" | "leave" | null>(null);
  const [login, setLogin] = useState<Row | null>(null);
  const confirm = useConfirm();
  const close = () => setOpen(null);
  const change = useAction((values: Row) => api.patch(`/students/${id}`, values), { done: "Changes saved", onDone: close, quiet: true });
  const guardian = useAction((values: Row) => api.post(`/students/${id}/guardians`, values), { done: "Guardian added", onDone: close, quiet: true });
  const place = useAction((values: Row) => api.put(`/students/${id}/section`, values), { done: "Section changed", onDone: close, quiet: true });
  const leave = useAction((values: Row) => api.post(`/students/${id}/leave-school`, values), { done: "Student taken off the rolls", onDone: close, quiet: true });
  const link = useAction(({ link_id, ...values }: Row) => api.patch(`/students/${id}/guardians/${link_id}`, values), { done: "Saved" });
  const unlink = useAction((linkId: string) => api.delete(`/students/${id}/guardians/${linkId}`), { done: "Guardian removed" });
  const access = useAction((body: Row) => api.post<Row>("/users/login", body), { onDone: setLogin });

  return (
    <Load query={query} rows={8}>
      {({ student: s, guardians, enrolments, attendance, results, fees, documents, loans, transport, incidents = [], achievements = [] }) => {
        const now = enrolments.find((e: Row) => e.status === "enrolled") ?? enrolments[0];
        const write = can("students.write");
        return (
          <Page
            back={{ to: "/app/students", label: "Students" }} title={s.full_name}
            intro={<span className="flex flex-wrap items-center gap-x-3 gap-y-1">{s.admission_no}{now?.section && <span>{now.section}{now.roll_no && `, roll no. ${now.roll_no}`}</span>}{s.status !== "active" && <Status value={s.status} />}{s.is_rte && <Tag tone="note">RTE</Tag>}</span>}
            actions={<>
              {can("fees.read") && <LinkButton to={`/app/fees/students/${id}`}>Fee account</LinkButton>}
              {write && <Button icon={<PencilSimple size={17} />} onClick={() => setOpen("edit")}>Edit</Button>}
              {write && s.status === "active" && <Menu items={[
                { label: "Change section", onSelect: () => setOpen("section") },
                can("documents.issue") && { label: "Print ID card", icon: <IdentificationCard size={17} />, onSelect: () => void openFile("/id-cards", undefined, { method: "POST", body: { student_ids: [id] } }) },
                can("users.write") && !s.user_id && { label: "Create a student sign-in", onSelect: () => access.mutate({ person: "student", person_id: id }) },
                can("users.write") && s.user_id && { label: "Give a new password", onSelect: () => access.mutate({ person: "student", person_id: id }) },
                { label: "Take off the rolls", danger: true, onSelect: () => setOpen("leave") },
              ]} trigger={(show) => <Button onClick={show}>More</Button>} />}
            </>}
            aside={<>
              <Sheet>
                <div className="flex items-center gap-3 px-4 py-4">
                  <Person name={s.full_name} fileId={s.photo_file_id} size={64} detail={`${words(s.gender)}, born ${date(s.date_of_birth)}`} />
                </div>
                {write && <div className="px-4 pb-4"><FilePick kind="student" accept="image/*" label={s.photo_file_id ? "Change photo" : "Add a photo"} onUploaded={(file) => change.mutate({ photo_file_id: file.id })} /></div>}
              </Sheet>
              <Sheet title="Parents and guardians" actions={write && <Button small icon={<Plus size={14} weight="bold" />} onClick={() => setOpen("guardian")}>Add</Button>}>
                <ul className="divide-y divide-rule">
                  {guardians.map((g: Row) => (
                    <li key={g.link_id} className="flex items-start justify-between gap-2 px-4 py-3">
                      <div className="min-w-0">
                        <p className="font-medium">{g.full_name} {g.is_primary && <Tag>Main contact</Tag>}</p>
                        <p className="text-soft">{words(g.relation)}{g.occupation && `, ${g.occupation.toLowerCase()}`}</p>
                        <a href={`tel:${g.phone.replaceAll(" ", "")}`} className="font-medium text-brand">{g.phone}</a>
                        {!g.can_pick_up && <p className="text-xs font-medium text-bad">May not collect the student</p>}
                        {g.user_id && <p className="text-xs text-soft">Uses the parent portal</p>}
                      </div>
                      {write && <Menu label={`Actions for ${g.full_name}`} items={[
                        !g.is_primary && { label: "Make main contact", onSelect: () => link.mutate({ ...pick(g), is_primary: true }) },
                        { label: g.can_pick_up ? "Don't allow collection" : "Allow collection", onSelect: () => link.mutate({ ...pick(g), can_pick_up: !g.can_pick_up }) },
                        can("users.write") && { label: g.user_id ? "Give a new password" : "Create a parent sign-in", onSelect: () => access.mutate({ person: "guardian", person_id: g.id }) },
                        guardians.length > 1 && { label: "Remove", danger: true, onSelect: async () => (await confirm({ title: `Remove ${g.full_name}?`, body: `They will no longer see ${s.full_name}'s records.`, action: "Remove", danger: true })) && unlink.mutate(g.link_id) },
                      ]} />}
                    </li>
                  ))}
                </ul>
              </Sheet>
              {has("transport") && transport && <Sheet title="Transport"><Facts columns={1} items={[["Route", `${transport.route}, ${transport.vehicle ?? "no bus yet"}`], ["Stop", `${transport.stop}, picked up at ${time(transport.pickup_at)}`], ["Driver", transport.driver && `${transport.driver}, ${transport.driver_phone}`]]} /></Sheet>}
            </>}
          >
            {s.medical_notes && <Notice tone="warn" title="Medical notes">{s.medical_notes}</Notice>}
            <Sheet>
              <Figures items={[
                ...(attendance ? [{ label: "Attendance this year", value: percent(attendance.summary.percent), detail: `${plural(attendance.summary.days, "day")} marked` }] : []),
                ...(fees ? [{ label: "Fees due", value: money(fees.due_paise), detail: fees.overdue_paise > 0 ? <span className="font-medium text-bad">{money(fees.overdue_paise)} overdue</span> : "Nothing overdue", to: can("fees.read") ? `/app/fees/students/${id}` : undefined }] : []),
                ...(results?.exams?.length ? [{ label: results.exams[0].exam, value: percent(results.exams[0].percent), detail: `Grade ${results.exams[0].grade}` }] : []),
                ...(loans ? [{ label: "Books on loan", value: count(loans.filter((l: Row) => !l.returned_on).length) }] : []),
              ]} />
            </Sheet>
            <Tabbed tabs={[
              { key: "details", label: "Details", content: <Facts columns={3} items={[["Admitted on", date(s.admitted_on)], ["Blood group", s.blood_group], ["House", s.house], ["Phone", s.phone], ["Email", s.email], ["Address", [s.address, s.city, s.state, s.pincode].filter(Boolean).join(", ")], ["Mother tongue", s.mother_tongue], ["Nationality", s.nationality], ["Previous school", s.previous_school], ["PEN", s.pen], ["APAAR ID", s.apaar_id], ["Social category", s.social_category?.toUpperCase()], ["Support needs", s.disability], ["Student sign-in", s.user_id ? "Yes" : "Not created"], ...(s.left_on ? [["Left on", `${date(s.left_on)}. ${s.leaving_reason}`] as [string, string]] : [])]} /> },
              { key: "attendance", label: "Attendance", hidden: !attendance, content: () => <AttendanceMonths data={attendance} /> },
              { key: "results", label: "Results", hidden: !results, content: () => <Results data={results} trend={trend.data} cardPath={(card) => `/report-cards/${card}/pdf`} /> },
              { key: "documents", label: "Documents", count: documents?.length, hidden: !documents, content: () => <Attachments entity="students" id={id} kind="student" rows={documents} canWrite={write} labels={["Birth certificate", "Transfer certificate", "Address proof", "Photograph", "Previous report card"]} /> },
              { key: "library", label: "Library", hidden: !loans || !has("library"), content: () => <DataTable label="Loans" rows={loans} columns={[{ key: "title", label: "Book" }, { key: "issued_on", label: "Issued", render: (l) => date(l.issued_on) }, { key: "due_on", label: "Due", render: (l) => date(l.due_on) }, { key: "returned_on", label: "Returned", render: (l) => (l.returned_on ? date(l.returned_on) : <Status value={l.is_overdue ? "overdue" : "issued"} />) }]} empty="No books borrowed yet" /> },
              { key: "conduct", label: "Conduct", content: () => <Conduct incidents={incidents} achievements={achievements} /> },
              { key: "history", label: "Years", content: () => <DataTable label="Years" rows={enrolments} columns={[{ key: "year", label: "Year" }, { key: "section", label: "Section" }, { key: "roll_no", label: "Roll no.", num: true }, { key: "started_on", label: "From", render: (e) => date(e.started_on) }, { key: "ended_on", label: "To", render: (e) => date(e.ended_on) }, { key: "status", label: "Status", render: (e) => <Status value={e.status} /> }]} /> },
            ]} />
            <Drawer open={open === "edit"} onClose={close} title={`Edit ${s.full_name}`}><Form fields={[...IDENTITY, ...PROFILE]} values={s} changesOnly submit="Save changes" onCancel={close} onSubmit={(v) => change.mutateAsync(v)} /></Drawer>
            <Drawer open={open === "guardian"} onClose={close} title="Add a parent or guardian">
              <Form fields={[{ name: "full_name", label: "Full name", required: true }, { name: "relation", label: "Relation", kind: "choice", required: true, choices: RELATIONS }, { name: "phone", label: "Phone", kind: "phone", required: true, help: "If this number is already on record, that person is linked." }, { name: "email", label: "Email", kind: "email" }, { name: "occupation", label: "Occupation", half: true }, { name: "is_primary", label: "Main contact", kind: "boolean" }]} submit="Add guardian" onCancel={close} onSubmit={(v) => guardian.mutateAsync(v)} />
            </Drawer>
            <Modal open={open === "section"} onClose={close} title="Change section"><Form fields={[{ name: "section_id", label: "New section", kind: "reference", reference: "sections", required: true }, { name: "roll_no", label: "Roll no.", kind: "integer", min: 1 }]} submit="Move student" onCancel={close} onSubmit={(v) => place.mutateAsync(v)} /></Modal>
            <Modal open={open === "leave"} onClose={close} title={`Take ${s.full_name} off the rolls`}>
              <Form danger fields={[{ name: "status", label: "Why", kind: "choice", required: true, choices: [["transferred", "Moving to another school"], ["withdrawn", "Withdrawn by the family"], ["alumni", "Finished school"]] }, { name: "on", label: "Last day", kind: "date", required: true, default: today(), max: today() }, { name: "reason", label: "Reason", required: true, max_length: 300, help: "Printed on the transfer certificate." }]} submit="Take off the rolls" onCancel={close} onSubmit={(v) => leave.mutateAsync(v)}><p className="text-soft">Records stay in place. Unpaid fees remain due.</p></Form>
            </Modal>
            <NewLogin login={login} onClose={() => setLogin(null)} />
          </Page>
        );
      }}
    </Load>
  );
}

const pick = ({ link_id, relation, is_primary, can_pick_up, is_emergency_contact }: Row) => ({ link_id, relation, is_primary, can_pick_up, is_emergency_contact });

/** The one time a generated password can be seen. */
export function NewLogin({ login, onClose }: { login: Row | null; onClose: () => void }) {
  return (
    <Modal open={login !== null} onClose={onClose} title="Sign-in details">
      {login && (
        <div className="space-y-3 px-5 pb-5">
          <p className="text-soft">Write these down or hand them over now. The password won't be shown again, and it must be changed at the first sign-in.</p>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-md bg-panel px-4 py-3 text-base"><dt className="text-soft">Sign-in ID</dt><dd className="font-semibold break-all">{login.identifier ?? login.username}</dd><dt className="text-soft">Password</dt><dd className="font-semibold break-all">{login.password}</dd></dl>
          <div className="flex justify-end"><Button look="primary" onClick={onClose}>Done</Button></div>
        </div>
      )}
    </Modal>
  );
}

/** Published results, newest first, each opening to its subjects. Shared with the parent and student portals. */
export function Results({ data, trend, cardPath, extra }: { data: Row; trend?: Row[]; cardPath: (id: string) => string; extra?: (subject: Row, exam: Row) => ReactNode }) {
  if (!data?.exams?.length) return <Empty title="No published results yet">Marks appear here once an examination is published.</Empty>;
  return (
    <div className="divide-y divide-rule">
      {data.report_cards?.length > 0 && (
        <ul className="px-4 py-2">
          {data.report_cards.map((r: Row) => <li key={r.id} className="flex items-center justify-between gap-3 py-1.5"><span className="font-medium">Report card, {r.year}</span><Button small icon={<DownloadSimple size={15} />} onClick={() => void openFile(cardPath(r.id))}>Open PDF</Button></li>)}
        </ul>
      )}
      {data.exams.map((e: Row, i: number) => (
        <details key={e.id} open={i === 0} className="group">
          <summary className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-canvas">
            <CaretRight aria-hidden size={14} weight="bold" className="transition-transform group-open:rotate-90" />
            <span className="min-w-0 flex-1 font-semibold">{e.exam}</span>
            {e.percent !== null && <span className="tabular-nums">{percent(e.percent)}</span>}
            {e.grade && <span className="font-semibold">{e.grade}</span>}
            <Status value={e.outcome} />
          </summary>
          <DataTable
            compact label={`${e.exam}, by subject`} rows={e.subjects} keyOf={(x) => x.subject_id}
            columns={[
              { key: "subject", label: "Subject" },
              { key: "parts", label: "Parts", minor: true, render: (x) => <span className="text-soft">{x.components.map((c: Row) => `${c.name} ${x.marks?.[c.code] ?? "–"}/${count(c.max)}`).join(", ")}</span> },
              { key: "total", label: "Marks", num: true, render: (x) => (x.state === "scored" ? `${count(x.total)} / ${count(x.max)}` : words(x.state)) },
              { key: "grade", label: "Grade", render: (x) => x.grade ?? "–" },
              ...(extra ? [{ key: "extra", label: "", render: (x: Row) => extra(x, e) }] : []),
            ]}
          />
        </details>
      ))}
      {trend && trend.length > 1 && <div className="pt-3"><h3 className="px-4 pb-1">Percent in each examination</h3><TimeChart label="Percent in each examination" xLabel={(x) => x} data={trend.map((t) => ({ x: t.exam, value: t.percent }))} series={[{ key: "value", label: "Percent" }]} format={percent} from={0} to={100} /></div>}
    </div>
  );
}

function Conduct({ incidents, achievements }: { incidents: Row[]; achievements: Row[] }) {
  if (!incidents.length && !achievements.length) return <Empty title="Nothing recorded" />;
  return (
    <ul className="divide-y divide-rule">
      {achievements.map((a) => <li key={a.id} className="flex justify-between gap-3 px-4 py-3"><span><span className="font-medium">{a.title}</span><span className="block text-xs text-soft">{words(a.level)} level, {words(a.category).toLowerCase()}</span></span><span className="text-soft">{date(a.awarded_on)}</span></li>)}
      {incidents.map((i) => <li key={i.id} className="px-4 py-3"><p className="flex justify-between gap-3"><span className="font-medium">{words(i.category)}</span><span className="text-soft">{date(i.happened_on)}</span></p><p className="max-w-[70ch] text-soft">{i.description}</p></li>)}
    </ul>
  );
}

const ACTIONS: [string, string][] = [["promote", "Promote"], ["retain", "Repeat the class"], ["graduate", "Finish school"]];

function Promotion() {
  const [section, setSection] = useState("");
  const [toYear, setToYear] = useState("");
  const [picked, setPicked] = useState<Record<string, string>>({});
  const query = useApi<Row[]>(section ? `/promotions/${section}` : null);
  const years = useApi<Paged>("/academics/years");
  const structure = useStructure();
  const [target, setTarget] = useState("");
  const confirm = useConfirm();
  const klass = structure.find((c) => c.sections.some((s) => s.id === section));
  const next = structure.filter((c) => klass && c.level === klass.level + 1 && (!klass.stream || c.stream === klass.stream)).flatMap((c) => c.sections.map((s) => [s.id, `${c.name} ${s.name}`] as [string, string]));
  const decide = useAction(() => api.post<Row>("/promotions", { to_year_id: toYear, section_id: section, decisions: query.data?.map((s) => { const action = picked[s.id] ?? s.suggestion; return { student_id: s.id, action, section_id: action === "promote" ? target || null : action === "retain" ? section : null }; }) }), { done: "Promotion saved for the next year", onDone: () => setPicked({}) });
  const upcoming = years.data?.items.filter((y) => !y.is_current && y.starts_on > today()) ?? [];
  const needsTarget = query.data?.some((s) => (picked[s.id] ?? s.suggestion) === "promote");
  return (
    <>
      <Toolbar>
        <SectionSelect value={section} onChange={(value) => { setSection(value); setPicked({}); setTarget(""); }} />
        <Select aria-label="Next year" className="!w-auto" empty="Into which year?" choices={upcoming.map((y) => [y.id, y.name])} value={toYear} onChange={(event) => setToYear(event.target.value)} />
        {next.length > 0 && <Select aria-label="Next section" className="!w-auto" empty="Into which section?" choices={next} value={target} onChange={(event) => setTarget(event.target.value)} />}
      </Toolbar>
      {!section ? <Empty title="Choose a section">Satrika suggests a decision for each student from the published annual result. You make the final choice.</Empty> : (
        <Load query={query}>
          {(rows) => (
            <>
              <DataTable label="Promotion" rows={rows} columns={[
                { key: "full_name", label: "Student", render: (s) => <Person name={s.full_name} detail={`Roll no. ${s.roll_no ?? "–"}`} fileId={s.photo_file_id} /> },
                { key: "percent", label: "Annual result", render: (s) => (s.percent === null ? <span className="text-soft">Not published</span> : <>{percent(s.percent)} <Status value={s.outcome} /></>) },
                { key: "attendance", label: "Attendance", num: true, render: (s) => percent(s.attendance) },
                { key: "reasons", label: "Note", minor: true, render: (s) => s.reasons.join(". ") || <span className="text-faint">–</span> },
                { key: "action", label: "Decision", render: (s) => <Select aria-label={`Decision for ${s.full_name}`} choices={ACTIONS} value={picked[s.id] ?? s.suggestion} onChange={(event) => setPicked({ ...picked, [s.id]: event.target.value })} /> },
              ]} />
              <div className="flex items-center justify-end gap-3 border-t border-rule px-4 py-3">
                {(!toYear || (needsTarget && !target)) && <p className="text-soft">Choose the next year and section above.</p>}
                <Button look="primary" busy={decide.isPending} disabled={!toYear || (needsTarget && !target)} onClick={async () => (await confirm({ title: `Save decisions for ${plural(rows.length, "student")}?`, body: "They will be placed in the next year. This year's records don't change.", action: "Save decisions" })) && decide.mutate()}>Save decisions</Button>
              </div>
            </>
          )}
        </Load>
      )}
    </>
  );
}

function Udise() {
  const query = useApi("/students-udise/check");
  return (
    <Load query={query}>
      {(d) => (
        <>
          <Figures items={[{ label: "Ready", value: `${count(d.complete)} of ${count(d.total)}` }, ...Object.entries(d.missing).filter(([, n]) => (n as number) > 0).map(([label, n]) => ({ label: `${label} missing`, value: count(n as number) }))]} />
          <p className="px-4 pb-3 text-soft">A guide to the student details UDISE+ asks for. Satrika doesn't submit to UDISE+. Export the list and enter it on the official portal.</p>
          <DataTable label="Incomplete records" rows={d.students} to={(s) => `/app/students/${s.id}`} columns={[{ key: "name", label: "Student", render: (s) => <Person name={s.name} detail={s.admission_no} /> }, { key: "section", label: "Section" }, { key: "missing", label: "Missing", render: (s) => s.missing.join(", ") }]} empty="Every record is complete" />
        </>
      )}
    </Load>
  );
}

