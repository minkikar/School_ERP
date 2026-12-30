import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, dateTime, money, percent, today, words } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Facts, Figures, Load, Notice, Pager, Person, Status, TextLink } from "../ui/basic";
import { Bars } from "../ui/charts";
import { Drawer, Modal, useToast } from "../ui/feedback";
import { type FieldSpec, Form, SearchBox, Select } from "../ui/form";
import { LinkSimple, Plus } from "../ui/icons";
import { Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Attachments } from "./attachments";
import { ClassSelect, useStructure } from "./pickers";
import { Register } from "./register";

const STAGES: [string, string][] = [["submitted", "Submitted"], ["under_review", "Under review"], ["documents_pending", "Documents pending"], ["assessment", "Assessment"], ["approved", "Approved"], ["waitlisted", "Waitlisted"], ["enrolled", "Enrolled"], ["rejected", "Not offered"], ["withdrawn", "Withdrawn"]];
const label = (stage: string) => STAGES.find(([value]) => value === stage)?.[1] ?? words(stage);

export default function Admissions() {
  const { school } = useMe();
  const { can } = useSession();
  const toast = useToast();
  const summary = useApi("/applications/summary");
  const link = `${location.origin}/apply/${school?.slug}`;
  return (
    <Page title="Admissions" actions={<Button icon={<LinkSimple size={17} />} onClick={async () => { await navigator.clipboard.writeText(link); toast("Link to your online form copied"); }}>Copy form link</Button>} intro={<>Families can apply online at <TextLink to={`/apply/${school?.slug}`} target="_blank">your admission form</TextLink>.</>}>
      <Tabbed tabs={[
        { key: "applications", label: "Applications", content: () => <Applications summary={summary.data} /> },
        { key: "enquiries", label: "Enquiries", count: summary.data?.follow_ups_due, content: () => <Enquiries /> },
        { key: "summary", label: "Summary", content: () => summary.data ? (
          <>
            <Figures items={[{ label: "Applications", value: count(Object.values(summary.data.applications as Record<string, number>).reduce((a, b) => a + b, 0)) }, { label: "Enquiries", value: count(Object.values(summary.data.enquiries as Record<string, number>).reduce((a, b) => a + b, 0)) }, { label: "Follow-ups due", value: count(summary.data.follow_ups_due) }]} />
            <div className="grid gap-x-8 sm:grid-cols-2">
              <div><h3 className="px-4 pb-2">Applications by class</h3><Bars label="Applications by class" format={count} rows={summary.data.by_class.map((r: Row) => ({ label: r.class, value: r.applications }))} /></div>
              <div><h3 className="px-4 pb-2">Where enquiries come from</h3><Bars label="Enquiry sources" format={count} rows={Object.entries(summary.data.sources as Record<string, number>).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ label: words(k), value: v }))} /></div>
            </div>
          </>
        ) : null },
      ]} actions={can("admissions.write") && <NewApplication />} />
    </Page>
  );
}

function Applications({ summary }: { summary?: Row }) {
  const [filters, set] = useFilters({ q: "", status: "", class_id: "", page: "1" });
  const list = useApi<Paged>("/applications", filters, { keep: true });
  return (
    <>
      <Toolbar>
        <SearchBox className="min-w-48 flex-1 sm:max-w-xs" label="Name, number or phone" value={filters.q} onChange={(q) => set({ q })} />
        <Select aria-label="Stage" className="!w-auto" empty="Every stage" choices={STAGES.map(([value, text]) => [value, summary?.applications[value] ? `${text} (${summary.applications[value]})` : text])} value={filters.status} onChange={(event) => set({ status: event.target.value })} />
        <ClassSelect value={filters.class_id} onChange={(class_id) => set({ class_id })} />
      </Toolbar>
      <DataTable
        label="Applications" rows={list.data?.items} error={list.error} retry={() => void list.refetch()} to={(a) => `/app/admissions/${a.id}`}
        columns={[
          { key: "child_name", label: "Child", render: (a) => <Person name={a.child_name} detail={a.number} /> }, { key: "class", label: "Class", render: (a) => a.labels.class_id },
          { key: "guardian_name", label: "Parent", render: (a) => <span>{a.guardian_name}<span className="block text-xs text-soft">{a.phone}</span></span> },
          { key: "status", label: "Stage", render: (a) => <Status value={a.status} label={label(a.status)} /> },
          { key: "fee", label: "Application fee", minor: true, render: (a) => (a.fee_paise ? (a.fee_paid ? "Paid" : `${money(a.fee_paise)} due`) : "None") }, { key: "created_at", label: "Received", minor: true, render: (a) => date(a.created_at) },
        ]}
        empty={<Empty title={filters.q || filters.status || filters.class_id ? "Nothing matches" : "No applications yet"}>Applications from your online form and from the front desk appear here.</Empty>}
      />
      {list.data && list.data.total > 0 && <Pager page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={(page) => set({ page: String(page) })} noun="application" />}
    </>
  );
}

const APPLICATION: FieldSpec[] = [
  { name: "child_name", label: "Child's name", required: true }, { name: "gender", label: "Gender", kind: "choice", required: true, choices: ["female", "male", "other"] },
  { name: "date_of_birth", label: "Date of birth", kind: "date", required: true, max: today() }, { name: "guardian_name", label: "Parent or guardian", required: true, half: true },
  { name: "guardian_relation", label: "Relation", kind: "choice", choices: ["mother", "father", "grandparent", "guardian"], default: "mother", required: true }, { name: "phone", label: "Phone", kind: "phone", required: true },
  { name: "email", label: "Email", kind: "email" }, { name: "address", label: "Address", kind: "long_text", max_length: 300 }, { name: "city", label: "City or town", half: true },
  { name: "previous_school", label: "Previous school", half: true }, { name: "previous_class", label: "Previous class", half: true }, { name: "is_rte", label: "Applying under RTE", kind: "boolean" },
];
/** The same questions are asked at the desk and on the public form. */
export const applicationFields = (classes: [string, string][]): FieldSpec[] => [{ name: "class_id", label: "Class applied for", kind: "choice", required: true, choices: classes }, ...APPLICATION];

function NewApplication() {
  const classes = useStructure();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const add = useAction((values: Row) => api.post<Row>("/applications", values), { done: (a) => `Application ${a.number} added`, onDone: (a) => navigate(`/app/admissions/${a.id}`), quiet: true });
  return (
    <>
      <Button small look="primary" icon={<Plus size={14} weight="bold" />} onClick={() => setOpen(true)}>New application</Button>
      <Drawer open={open} onClose={() => setOpen(false)} title="New application"><Form fields={[...applicationFields(classes.map((c) => [c.id, c.name])), { name: "fee_paise", label: "Application fee", kind: "money" }]} submit="Add application" onCancel={() => setOpen(false)} onSubmit={(v) => add.mutateAsync(v)} /></Drawer>
    </>
  );
}

function Enquiries() {
  const navigate = useNavigate();
  const convert = useAction((e: Row) => api.post<Row>("/applications", { ...e.values, enquiry_id: e.id }), { done: "Application started", onDone: (a) => navigate(`/app/admissions/${a.id}`), quiet: true });
  const [turning, setTurning] = useState<Row | null>(null);
  const classes = useStructure();
  return (
    <>
      <Register resource="enquiries" columns={["child_name", "class_id", "guardian_name", "phone", "stage", "follow_up_on", "source"]} rowActions={(e) => [{ label: "Turn into an application", onSelect: () => setTurning(e) }]} />
      <Drawer open={turning !== null} onClose={() => setTurning(null)} title="Start an application">{turning && <Form values={turning} fields={applicationFields(classes.map((c) => [c.id, c.name]))} submit="Add application" onCancel={() => setTurning(null)} onSubmit={(values) => convert.mutateAsync({ id: turning.id, values })} />}</Drawer>
    </>
  );
}

const MOVES: Record<string, string> = { under_review: "Start review", documents_pending: "Ask for documents", assessment: "Send to assessment", approved: "Offer a seat", waitlisted: "Put on the waiting list", rejected: "Don't offer a seat", withdrawn: "Mark as withdrawn" };

export function ApplicationPage() {
  const { id = "" } = useParams();
  const { can } = useSession();
  const navigate = useNavigate();
  const query = useApi(`/applications/${id}`);
  const [moving, setMoving] = useState<string | null>(null);
  const [open, setOpen] = useState<"fee" | "enrol" | null>(null);
  const structure = useStructure();
  const close = () => { setMoving(null); setOpen(null); };
  const move = useAction((values: Row) => api.post(`/applications/${id}/move`, { ...values, status: moving }), { done: "Application moved. The family has been told.", onDone: close, quiet: true });
  const fee = useAction((values: Row) => api.post(`/applications/${id}/fee`, values), { done: "Fee recorded", onDone: close, quiet: true });
  const enrol = useAction((values: Row) => api.post<Row>(`/applications/${id}/enrol`, values), { done: "Student enrolled", onDone: (s) => navigate(`/app/students/${s.student_id}`), quiet: true });
  const write = can("admissions.write");
  return (
    <Load query={query} rows={8}>
      {(a) => {
        const sections = structure.find((c) => c.id === a.class_id)?.sections ?? [];
        const [first, ...others] = a.next as string[];
        return (
          <Page
            title={a.child_name} back={{ to: "/app/admissions", label: "Admissions" }} intro={<span className="flex flex-wrap items-center gap-3">{a.number}<span>{a.labels.class_id}, {a.labels.academic_year_id}</span><Status value={a.status} label={label(a.status)} /></span>}
            actions={write && <>{a.can_enrol && <Button look="primary" onClick={() => setOpen("enrol")}>Enrol the student</Button>}{first && !a.can_enrol && <Button look="primary" onClick={() => setMoving(first)}>{MOVES[first]}</Button>}{(a.can_enrol ? a.next : others).map((next: string) => <Button key={next} onClick={() => setMoving(next)}>{MOVES[next]}</Button>)}</>}
            aside={<Sheet title="Progress"><ol className="px-4 pb-4">{[...a.events].reverse().map((e: Row) => <li key={e.id} className="border-b border-rule py-2 last:border-0"><p className="font-medium">{label(e.to_status)}</p><p className="text-xs text-soft">{dateTime(e.created_at)}, {e.actor}</p>{e.note && <p className="text-soft">{e.note}</p>}</li>)}</ol></Sheet>}
          >
            {a.student_id && <Notice tone="good" title="This child is now a student" action={<TextLink to={`/app/students/${a.student_id}`}>Open the record</TextLink>} />}
            {a.fee_paise > 0 && !a.fee_paid && <Notice tone="warn" title={`Application fee of ${money(a.fee_paise)} not received`} action={write && <Button small onClick={() => setOpen("fee")}>Record payment</Button>} />}
            <Sheet title="Application"><Facts columns={3} items={[["Date of birth", date(a.date_of_birth)], ["Gender", words(a.gender)], ["Under RTE", a.is_rte ? "Yes" : "No"], ["Parent or guardian", `${a.guardian_name} (${a.guardian_relation})`], ["Phone", a.phone], ["Email", a.email], ["Address", [a.address, a.city].filter(Boolean).join(", ")], ["Previous school", a.previous_school], ["Previous class", a.previous_class], ["Assessment", a.assessment_score === null ? null : percent(a.assessment_score)], ["Received on", date(a.created_at)]]} /></Sheet>
            <Sheet title="Documents"><Attachments entity="applications" id={id} kind="admission" canWrite={write} labels={["Birth certificate", "Photograph", "Address proof", "Previous report card", "Transfer certificate"]} empty="No documents received yet" /></Sheet>
            <Modal open={moving !== null} onClose={close} title={moving ? MOVES[moving] : ""}>{moving && <Form fields={[...(a.status === "assessment" ? [{ name: "assessment_score", label: "Assessment score, out of 100", kind: "decimal" as const, min: 0, max: 100 }] : []), { name: "note", label: "Note", kind: "long_text", max_length: 500, required: moving === "rejected" || moving === "documents_pending", help: moving === "documents_pending" ? "Say which documents are needed. The family sees this." : "Kept with the application." }]} submit={MOVES[moving]} danger={moving === "rejected"} onCancel={close} onSubmit={(v) => move.mutateAsync(v)} />}</Modal>
            <Modal open={open === "fee"} onClose={close} title="Record the application fee"><Form fields={[{ name: "reference", label: "Receipt or transaction number", required: true }]} submit="Record payment" onCancel={close} onSubmit={(v) => fee.mutateAsync(v)} /></Modal>
            <Modal open={open === "enrol"} onClose={close} title={`Enrol ${a.child_name}`}><Form fields={[{ name: "section_id", label: "Section", kind: "choice", required: true, choices: sections.map((s) => [s.id, `${a.labels.class_id} ${s.name} (${s.capacity - s.students} seats left)`]) }, { name: "admitted_on", label: "Admitted on", kind: "date", default: today() }]} submit="Enrol" onCancel={close} onSubmit={(v) => enrol.mutateAsync(v)}><p className="text-soft">This creates the student and parent records and issues the fees that apply from today.</p></Form></Modal>
          </Page>
        );
      }}
    </Load>
  );
}
