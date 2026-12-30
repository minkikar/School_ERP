import { useState } from "react";
import { type Row, api, openFile } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { date } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Status } from "../ui/basic";
import { Drawer, Modal } from "../ui/feedback";
import { type FieldSpec, Form, Select } from "../ui/form";
import { IdentificationCard, Plus, Printer } from "../ui/icons";
import { Menu, Page, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { JobNotice } from "./exams";
import { SectionSelect } from "./pickers";

const KINDS: [string, string][] = [["bonafide", "Bonafide certificate"], ["transfer", "Transfer certificate"], ["character", "Character certificate"], ["participation", "Certificate of participation"], ["course_completion", "Certificate of completion"], ["experience", "Experience certificate"]];
const is = (...kinds: string[]) => (v: Row) => kinds.includes(v.kind);

const ISSUE: FieldSpec[] = [
  { name: "kind", label: "Certificate", kind: "choice", required: true, choices: KINDS, default: "bonafide" },
  { name: "student_id", label: "Student", kind: "reference", reference: "students", required: true, when: (v) => v.kind !== "experience" },
  { name: "employee_id", label: "Staff member", kind: "reference", reference: "employees", required: true, when: is("experience") },
  { name: "purpose", label: "Purpose", half: true, placeholder: "Passport application", when: is("bonafide") },
  { name: "event", label: "Event or course", required: true, when: is("participation", "course_completion") },
  { name: "reason", label: "Reason for leaving", required: true, when: is("transfer") },
  { name: "conduct", label: "Conduct", half: true, placeholder: "Good", when: is("transfer", "character", "experience") },
  { name: "remarks", label: "Remarks", max_length: 300, when: (v) => v.kind !== "bonafide" },
];

export default function Documents() {
  const { can } = useSession();
  const [{ kind }, set] = useFilters({ kind: "" });
  const query = useApi<Row[]>("/certificates", { kind });
  const [issuing, setIssuing] = useState(false);
  const [revoking, setRevoking] = useState<Row | null>(null);
  const issue = useAction(({ kind: k, student_id = null, employee_id = null, ...details }: Row) => api.post<Row>("/certificates", { kind: k, student_id, employee_id, details }), { done: (c) => `Certificate ${c.number} issued`, onDone: (c) => { setIssuing(false); void openFile(`/certificates/${c.id}/pdf`); }, quiet: true });
  const revoke = useAction((v: Row) => api.post(`/certificates/${revoking?.id}/revoke`, v), { done: "Certificate revoked", onDone: () => setRevoking(null), quiet: true });
  return (
    <Page title="Certificates and ID cards" actions={can("documents.issue") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setIssuing(true)}>Issue a certificate</Button>}>
      <Tabbed tabs={[
        { key: "certificates", label: "Certificates", content: () => (
          <>
            <Toolbar><Select aria-label="Kind" className="!w-auto" empty="Every kind" choices={KINDS} value={kind} onChange={(event) => set({ kind: event.target.value })} /></Toolbar>
            <DataTable label="Certificates" rows={query.data} error={query.error} columns={[{ key: "name", label: "Issued to", render: (c) => <span className="font-medium">{c.name}</span> }, { key: "title", label: "Certificate", render: (c) => <span>{c.title}<span className="block text-xs text-soft">{c.number}</span></span> }, { key: "issued_on", label: "Date", render: (c) => date(c.issued_on) }, { key: "status", label: "Status", render: (c) => <Status value={c.status} /> }]}
              actions={(c) => <Menu label={`Actions for ${c.number}`} items={[{ label: "Open PDF", icon: <Printer size={17} />, onSelect: () => void openFile(`/certificates/${c.id}/pdf`) }, can("documents.issue") && c.status === "issued" && { label: "Revoke", danger: true, onSelect: () => setRevoking(c) }]} />}
              empty={<Empty title="No certificates yet">Each one carries a QR code, so anyone can check that it is genuine.</Empty>} />
          </>
        ) },
        { key: "cards", label: "ID cards", hidden: !can("documents.issue"), content: () => <IdCards /> },
      ]} />
      <Drawer open={issuing} onClose={() => setIssuing(false)} title="Issue a certificate"><Form fields={ISSUE} submit="Issue certificate" onCancel={() => setIssuing(false)} onSubmit={(v) => issue.mutateAsync(v)}><p className="text-soft">A transfer certificate can be issued only after fees and library books are cleared. It also takes the student off the rolls.</p></Form></Drawer>
      <Modal open={revoking !== null} onClose={() => setRevoking(null)} title={`Revoke ${revoking?.number}`}><Form danger fields={[{ name: "reason", label: "Reason", kind: "long_text", required: true, max_length: 240 }]} submit="Revoke certificate" onCancel={() => setRevoking(null)} onSubmit={(v) => revoke.mutateAsync(v)}><p className="text-soft">Anyone who scans it will see that it is no longer valid.</p></Form></Modal>
    </Page>
  );
}

function IdCards() {
  const [section, setSection] = useState("");
  const [job, setJob] = useState<string | null>(null);
  const make = useAction(() => api.post<Row>("/document-jobs", { kind: "id_cards", section_id: section }), { onDone: (j) => setJob(j.id) });
  return (
    <>
      <Toolbar><SectionSelect value={section} onChange={setSection} /><Button look="primary" icon={<IdentificationCard size={17} />} disabled={!section} busy={make.isPending} onClick={() => make.mutate()}>Make ID cards</Button></Toolbar>
      {job ? <JobNotice id={job} onClose={() => setJob(null)} /> : <Empty title="ID cards for a whole section">Add photos to student records first. Cards print ten to an A4 page. For one student, use “Print ID card” on their page.</Empty>}
    </>
  );
}

