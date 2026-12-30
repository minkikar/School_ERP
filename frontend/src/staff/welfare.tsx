import { type Row, api } from "../lib/api";
import { useAction } from "../lib/data";
import { dateTime } from "../lib/format";
import { useSession } from "../lib/session";
import { Notice, Status } from "../ui/basic";
import { useConfirm } from "../ui/feedback";
import { Page, Sheet, Tabbed } from "../ui/page";
import { Register } from "./register";

export default function Discipline() {
  const { can } = useSession();
  const confirm = useConfirm();
  const inform = useAction((id: string) => api.post(`/incidents/${id}/inform-parent`), { done: "The parents have been told" });
  return (
    <Page title="Discipline" intro="Good conduct can be recorded here too.">
      <Tabbed tabs={[
        { key: "incidents", label: "Incidents", content: () => <Register resource="incidents" addLabel="Record an incident" columns={["student_id", "category", "description", "severity", "happened_on", "status"]} rowActions={(i) => (can("discipline.write") && !i.parent_informed_at ? [{ label: "Tell the parents", onSelect: async () => (await confirm({ title: "Tell the parents?", body: "They will see the category, date and description in their portal.", action: "Tell them" })) && inform.mutate(i.id) }] : [])} /> },
        { key: "actions", label: "Actions taken", content: () => <Register resource="disciplinary_actions" addLabel="Record an action" /> },
      ]} />
    </Page>
  );
}

export function Counselling() {
  return (
    <Page title="Counselling">
      <Notice title="Private notes stay with counsellors">Only people with counselling access can open this page. Parents see an appointment only when you choose to tell them, and never the notes.</Notice>
      <Sheet><Register resource="counselling_sessions" addLabel="Book a session" columns={["student_id", "scheduled_at", "reason", "status", "follow_up_on"]} show={{ scheduled_at: (s: Row) => dateTime(s.scheduled_at), status: (s: Row) => <Status value={s.status} /> }} /></Sheet>
    </Page>
  );
}
