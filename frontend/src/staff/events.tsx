import { useState } from "react";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { dateTime, plural } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Load, Status, Tag } from "../ui/basic";
import { Drawer, useConfirm } from "../ui/feedback";
import { Form, Input, Select } from "../ui/form";
import { Menu, Page, Tabbed } from "../ui/page";
import { DataTable } from "../ui/table";
import { Register, toSpec, useMeta } from "./register";

export default function Events() {
  const { can } = useSession();
  return (
    <Page title="Events and achievements">
      <Tabbed tabs={[
        { key: "events", label: "Events", content: () => <EventList canWrite={can("events.write")} /> },
        { key: "achievements", label: "Achievements", content: () => <Register resource="achievements" addLabel="Record an achievement" /> },
      ]} />
    </Page>
  );
}

function EventList({ canWrite }: { canWrite: boolean }) {
  const query = useApi<Row[]>("/events/summary");
  const meta = useMeta("school_events");
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const [people, setPeople] = useState<Row | null>(null);
  const confirm = useConfirm();
  const save = useAction((v: Row) => (editing === "new" ? api.post("/events", v) : api.patch(`/events/${(editing as Row).id}`, v)), { done: "Event saved", onDone: () => setEditing(null), quiet: true });
  const publish = useAction((id: string) => api.post(`/events/${id}/publish`), { done: "Event published. Families have been told." });
  return (
    <>
      {canWrite && <div className="flex justify-end border-b border-rule px-4 py-2.5"><Button look="primary" onClick={() => setEditing("new")}>Plan an event</Button></div>}
      <Load query={query}>{(rows) => !rows.length ? <Empty title="No events yet" /> : (
        <ul className="divide-y divide-rule">{rows.map((e) => (
          <li key={e.id} className="flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3.5">
            <div className="min-w-52 flex-1"><p className="text-base font-semibold">{e.title}</p><p className="text-soft">{dateTime(e.starts_at)}{e.venue && `, ${e.venue}`}</p></div>
            <span>{plural(e.registered, "student")}{e.capacity && ` of ${e.capacity}`}</span>{e.needs_consent && <Tag tone="note">Needs consent</Tag>}<Status value={e.status} />
            <span className="flex items-center gap-1.5">{canWrite && e.status === "draft" && <Button small look="primary" onClick={async () => (await confirm({ title: `Publish ${e.title}?`, body: "Families will be told and students can join.", action: "Publish" })) && publish.mutate(e.id)}>Publish</Button>}<Button small onClick={() => setPeople(e)}>Students</Button>{canWrite && <Menu label={`Actions for ${e.title}`} items={[{ label: "Edit", onSelect: () => setEditing(e) }]} />}</span>
          </li>
        ))}</ul>
      )}</Load>
      <Drawer open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "Plan an event" : "Edit event"}>{editing && meta && <Form fields={meta.fields.filter((f) => f.editable && f.kind !== "id" && (editing !== "new" || f.name !== "status")).map(toSpec)} values={editing === "new" ? null : editing} changesOnly={editing !== "new"} submit="Save event" onCancel={() => setEditing(null)} onSubmit={(v) => save.mutateAsync(v)} />}</Drawer>
      <Drawer wide open={people !== null} onClose={() => setPeople(null)} title={people?.title ?? ""}>{people && <Registrations event={people} canWrite={canWrite} />}</Drawer>
    </>
  );
}

const RESULT: [string, string][] = [["registered", "Registered"], ["attended", "Took part"], ["absent", "Absent"], ["withdrawn", "Withdrawn"]];

function Registrations({ event, canWrite }: { event: Row; canWrite: boolean }) {
  const query = useApi<Row[]>(`/events/${event.id}/registrations`);
  const add = useAction((v: Row) => api.post(`/events/${event.id}/registrations`, v), { done: "Students added", quiet: true });
  const change = useAction(({ id, ...v }: Row) => api.patch(`/event-registrations/${id}`, v), { done: "Saved" });
  return (
    <>
      {canWrite && <Form key={query.data?.length ?? 0} fields={[{ name: "student_ids", label: "Add students", kind: "references", reference: "students", required: true }]} submit="Add" onSubmit={(v) => add.mutateAsync(v)} />}
      <DataTable label="Students" rows={query.data} error={query.error} columns={[
        { key: "student", label: "Student", render: (r) => r.student ?? r.labels?.student_id }, { key: "status", label: "Status", render: (r) => (canWrite ? <Select aria-label={`Status of ${r.student}`} className="!w-36" choices={RESULT} value={r.status} onChange={(e) => change.mutate({ id: r.id, status: e.target.value, position: r.position })} /> : <Status value={r.status} />) },
        { key: "position", label: "Position", render: (r) => (canWrite ? <Input aria-label={`Position of ${r.student}`} className="!w-32" defaultValue={r.position} placeholder="First" onBlur={(e) => e.target.value !== r.position && change.mutate({ id: r.id, status: r.status, position: e.target.value })} /> : r.position || "–") },
      ]} empty={<Empty title="Nobody has joined yet" />} />
    </>
  );
}
