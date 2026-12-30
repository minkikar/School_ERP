import { useState } from "react";
import { type Row, api, openStored } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { date, size } from "../lib/format";
import { Button, Empty, Status } from "../ui/basic";
import { useConfirm } from "../ui/feedback";
import { FilePick, Input } from "../ui/form";
import { Menu } from "../ui/page";

type Props = { entity: string; id: string; kind: string; rows?: Row[]; canWrite?: boolean; labels?: string[]; empty?: string };

/** Files attached to any record, each with a name and, for documents that need checking, a status. */
export function Attachments({ entity, id, kind, rows, canWrite, labels = [], empty = "No documents yet" }: Props) {
  const loaded = useApi<Row[]>(rows ? null : `/attachments/${entity}/${id}`);
  const items = rows ?? loaded.data ?? [];
  const [label, setLabel] = useState("");
  const confirm = useConfirm();
  const attach = useAction((fileId: string) => api.post("/attachments", { entity, entity_id: id, file_id: fileId, label }), { done: "Document added", onDone: () => setLabel("") });
  const mark = useAction(({ link, status }: { link: string; status: string }) => api.patch(`/attachments/${link}`, { status, remarks: "" }), { done: "Saved" });
  const remove = useAction((link: string) => api.delete(`/attachments/${link}`), { done: "Document removed" });
  return (
    <>
      {canWrite && (
        <div className="flex flex-wrap items-end gap-2 border-b border-rule px-4 py-3">
          <label className="min-w-48 flex-1 sm:max-w-xs">
            <span className="mb-1 block font-medium">Document name</span>
            <Input list={`labels-${id}`} value={label} onChange={(event) => setLabel(event.target.value)} placeholder={labels[0] ?? "What is it?"} />
            <datalist id={`labels-${id}`}>{labels.map((l) => <option key={l} value={l} />)}</datalist>
          </label>
          <FilePick kind={kind} onUploaded={(file) => attach.mutate(file.id)} label="Add file" />
        </div>
      )}
      {items.length ? (
        <ul className="divide-y divide-rule">
          {items.map((f) => (
            <li key={f.id} className="flex items-center gap-3 px-4 py-2.5">
              <button type="button" className="min-w-0 flex-1 text-left" onClick={() => void openStored(f.file_id)}>
                <span className="block truncate font-medium text-brand underline decoration-brand/35 underline-offset-[3px]">{f.label}</span>
                <span className="block truncate text-xs text-soft">{f.name}, {size(f.size)}, added {date(f.created_at)}</span>
              </button>
              {f.status !== "uploaded" && <Status value={f.status} />}
              {canWrite && <Menu label={`Actions for ${f.label}`} items={[
                f.status !== "verified" && { label: "Mark as checked", onSelect: () => mark.mutate({ link: f.id, status: "verified" }) },
                f.status !== "rejected" && { label: "Mark as not acceptable", onSelect: () => mark.mutate({ link: f.id, status: "rejected" }) },
                { label: "Remove", danger: true, onSelect: async () => (await confirm({ title: `Remove ${f.label}?`, action: "Remove", danger: true })) && remove.mutate(f.id) },
              ]} />}
            </li>
          ))}
        </ul>
      ) : <Empty title={empty} />}
    </>
  );
}

/** Files on something being read, such as a circular or an assignment. */
export function FileLinks({ files }: { files?: Row[] }) {
  if (!files?.length) return null;
  return <ul className="mt-3 flex flex-wrap gap-2">{files.map((f) => <li key={f.id ?? f.file_id}><Button small onClick={() => void openStored(f.file_id ?? f.id)}>{f.label ?? f.name}</Button></li>)}</ul>;
}
