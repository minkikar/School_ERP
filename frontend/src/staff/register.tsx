import { type ReactNode, useRef, useState } from "react";
import { type Paged, type Row, api, openFile } from "../lib/api";
import type { LookupTable, RegisterKey } from "../lib/names";
import { useAction, useApi, useFilters } from "../lib/data";
import { date, dateTime, money, plural, time, words } from "../lib/format";
import { Button, Empty, IconButton, Loading, Notice, Pager, Status } from "../ui/basic";
import { Drawer, useConfirm } from "../ui/feedback";
import { type FieldSpec, Form, SearchBox, Select, WEEKDAYS } from "../ui/form";
import { DownloadSimple, Plus, Trash, UploadSimple } from "../ui/icons";
import { Menu, Toolbar } from "../ui/page";
import { type Column, DataTable } from "../ui/table";

export type FieldMeta = { name: string; label: string; kind: string; editable: boolean; required: boolean; choices?: string[]; reference?: LookupTable; help?: string; max_length?: number; default?: unknown };
export type Meta = { key: string; label: string; plural: string; path: string; help: string; columns: string[]; filters: string[]; search: boolean; order: string; actions: string[]; fields: FieldMeta[] };

export function useMeta(key: RegisterKey): Meta | null | undefined {
  const { data } = useApi<Meta[]>("/meta/resources");
  return data && (data.find((m) => m.key === key) ?? null);
}

const STATE_LIKE = new Set(["status", "stage", "severity", "priority"]);

export function showField(field: FieldMeta, row: Row): ReactNode {
  const value = row[field.name];
  if (field.kind === "boolean") return value ? "Yes" : "No";
  if (value === null || value === undefined || value === "") return <span className="text-faint">–</span>;
  switch (field.kind) {
    case "money": return money(value);
    case "date": return date(value);
    case "datetime": return dateTime(value);
    case "time": return time(value);
    case "weekday": return (WEEKDAYS[value] as [string, string])[1];
    case "choice": return STATE_LIKE.has(field.name) ? <Status value={value} /> : words(value);
    case "reference": return row.labels?.[field.name] || <span className="text-faint">–</span>;
    case "long_text": return <span className="line-clamp-2 max-w-[48ch]">{value}</span>;
    default: return String(value);
  }
}

const NUMERIC = new Set(["money", "integer", "decimal"]);

export function toSpec(field: FieldMeta): FieldSpec {
  return { ...field, kind: field.kind as FieldSpec["kind"], half: Boolean(field.max_length && field.max_length <= 60) || undefined };
}

type Props = {
  resource: RegisterKey;
  /** Always sent with the list request, and hidden from the filters. */
  params?: Row;
  /** Filled in on new records and left out of the form. */
  fixed?: Row;
  columns?: string[];
  hide?: string[];
  change?: Record<string, Partial<FieldSpec>>;
  show?: Record<string, (row: Row) => ReactNode>;
  rowActions?: (row: Row) => { label: string; onSelect: () => void; danger?: boolean }[];
  onRow?: (row: Row) => void;
  tools?: ReactNode;
  empty?: string;
  intro?: ReactNode;
  addLabel?: string;
};

/** Any plain list of records: search, filter, sort, add, edit, delete, import and export. */
export function Register({ resource, params = {}, fixed = {}, columns, hide = [], change = {}, show = {}, rowActions, onRow, tools, empty, intro, addLabel }: Props) {
  const meta = useMeta(resource);
  const [filters, setFilters] = useFilters({ q: "", page: "1", sort: "", ...Object.fromEntries((meta?.filters ?? []).map((f) => [f, ""])) } as Record<string, string>);
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const list = useApi<Paged>(meta ? meta.path : null, { ...filters, ...params }, { keep: true });
  const confirm = useConfirm();
  const remove = useAction((row: Row) => api.delete(`${meta?.path}/${row.id}`), { done: `${meta?.label} deleted` });
  const save = useAction((values: Row) => (editing === "new" ? api.post(meta?.path as string, { ...values, ...fixed }) : api.patch(`${meta?.path}/${(editing as Row).id}`, values)), { done: editing === "new" ? `${meta?.label} added` : "Changes saved", onDone: () => setEditing(null), quiet: true });

  if (meta === undefined) return <Loading />;
  if (meta === null) return <Empty title="You don't have access to this list">Ask your school administrator if you need it.</Empty>;

  const byName = new Map(meta.fields.map((f) => [f.name, f]));
  const cells: Column[] = (columns ?? meta.columns).map((name, index) => {
    const field = byName.get(name);
    return { key: name, label: change[name]?.label ?? field?.label ?? words(name), num: field && NUMERIC.has(field.kind), sort: field && field.kind !== "reference" ? name : undefined, minor: index > 4, render: show[name] ?? (field ? (row) => showField(field, row) : undefined) };
  });
  const specs = meta.fields.filter((f) => f.editable && f.kind !== "json" && f.kind !== "id" && !(f.name in fixed) && !hide.includes(f.name)).map((f) => ({ ...toSpec(f), ...change[f.name] }));
  const choices = meta.filters.filter((f) => !(f in params)).map((f) => byName.get(f)).filter((f): f is FieldMeta => Boolean(f?.choices) || f?.kind === "boolean");
  const can = (action: string) => meta.actions.includes(action);
  const filtered = Boolean(filters.q || choices.some((f) => filters[f.name]));

  return (
    <>
      {intro}
      <Toolbar>
        {meta.search && <SearchBox className="min-w-48 flex-1 sm:max-w-xs" label={`Search ${meta.plural.toLowerCase()}`} value={filters.q} onChange={(q) => setFilters({ q })} />}
        {choices.map((f) => <Select key={f.name} aria-label={f.label} className="!w-auto max-w-44" empty={`${f.label}: all`} choices={f.kind === "boolean" ? [["true", `${f.label}: yes`], ["false", `${f.label}: no`]] : (f.choices ?? [])} value={filters[f.name]} onChange={(event) => setFilters({ [f.name]: event.target.value })} />)}
        <span className="ml-auto flex items-center gap-1.5">
          {tools}
          <Menu label="Import and export" trigger={(open) => <IconButton label="Import and export" icon={<DownloadSimple size={19} />} onClick={open} />} items={[
            { label: "Download as Excel", icon: <DownloadSimple size={17} />, onSelect: () => void openFile(`${meta.path}/export`, { ...filters, ...params }) },
            { label: "Download as CSV", icon: <DownloadSimple size={17} />, onSelect: () => void openFile(`${meta.path}/export`, { ...filters, ...params, format: "csv" }) },
            can("import") && can("create") && { label: "Import from a file", icon: <UploadSimple size={17} />, onSelect: () => setImporting(true) },
          ]} />
          {can("create") && <Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setEditing("new")}>{addLabel ?? `Add ${meta.label.toLowerCase()}`}</Button>}
        </span>
      </Toolbar>
      <DataTable
        label={meta.plural} columns={cells} rows={list.data?.items} error={list.error} retry={() => void list.refetch()} sort={filters.sort || meta.order} onSort={(sort) => setFilters({ sort })}
        onRow={onRow ?? (can("update") ? (row) => setEditing(row) : undefined)}
        actions={rowActions || can("delete") ? (row) => <Menu items={[...(rowActions?.(row) ?? []), can("delete") && { label: "Delete", danger: true, icon: <Trash size={17} />, onSelect: async () => (await confirm({ title: `Delete this ${meta.label.toLowerCase()}?`, body: "This can't be undone.", action: "Delete", danger: true })) && remove.mutate(row) }]} /> : undefined}
        empty={<Empty title={filtered ? "Nothing matches these filters" : `No ${meta.plural.toLowerCase()} yet`} action={!filtered && can("create") ? <Button look="primary" onClick={() => setEditing("new")}>{addLabel ?? `Add the first ${meta.label.toLowerCase()}`}</Button> : undefined}>{filtered ? "Try fewer filters or another word." : (empty ?? meta.help)}</Empty>}
      />
      {list.data && list.data.total > 0 && <Pager page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={(page) => setFilters({ page: String(page) })} noun={meta.label.toLowerCase()} />}
      <Drawer open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? `Add ${meta.label.toLowerCase()}` : `Change ${meta.label.toLowerCase()}`}>
        {editing !== null && <Form key={editing === "new" ? "new" : editing.id} fields={specs} values={editing === "new" ? null : editing} changesOnly={editing !== "new"} submit={editing === "new" ? `Add ${meta.label.toLowerCase()}` : "Save changes"} onCancel={() => setEditing(null)} onSubmit={(values) => save.mutateAsync(values)} />}
      </Drawer>
      <Drawer open={importing} onClose={() => setImporting(false)} title={`Import ${meta.plural.toLowerCase()}`}>
        <Importer path={`${meta.path}/import`} noun={meta.label.toLowerCase()} columns={meta.fields.filter((f) => f.editable && f.kind !== "json").map((f) => ({ label: f.label, required: f.required }))} onDone={() => setImporting(false)} />
      </Drawer>
    </>
  );
}

type Report = { rows: number; valid: number; created: number; error_count: number; errors: { row: number; problems: Record<string, string> }[]; preview: { row: number; values: Record<string, string> }[]; ignored_columns: string[] };

/** Checks the whole file first and shows every problem by row. Nothing is saved until all rows are right. */
export function Importer({ path, noun, columns, onDone, template }: { path: string; noun: string; columns: { label: string; required: boolean }[]; onDone: () => void; template?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const check = useAction((chosen: File) => api.upload<Report>(path, chosen), { onDone: setReport, refresh: ["none"] });
  const commit = useAction(() => api.upload<Report>(path, file as File, {}, { commit: true }), { done: (r) => `Imported ${plural(r.created, noun)}`, onDone });
  const choose = (chosen: File | undefined) => {
    if (!chosen) return;
    setFile(chosen);
    setReport(null);
    check.mutate(chosen);
  };
  return (
    <div className="space-y-4 px-5 pb-6">
      <p className="text-soft">Use an Excel or CSV file with one {noun} per row and these headings in the first row. Order doesn't matter.</p>
      <ul className="flex flex-wrap gap-1.5">{columns.map((c) => <li key={c.label} className="rounded-sm bg-panel px-2 py-0.5 text-xs">{c.label}{c.required && <span className="text-bad"> *</span>}</li>)}</ul>
      <input ref={input} type="file" accept=".xlsx,.csv" className="sr-only" aria-label="File to import" onChange={(event) => { choose(event.target.files?.[0]); event.target.value = ""; }} />
      <div className="flex flex-wrap gap-2">
        <Button icon={<UploadSimple size={17} />} busy={check.isPending} onClick={() => input.current?.click()}>{file ? "Choose another file" : "Choose a file"}</Button>
        {template && <Button look="quiet" icon={<DownloadSimple size={17} />} onClick={() => void openFile(template)}>Get the template</Button>}
      </div>
      {file && <p className="font-medium">{file.name}</p>}
      {report && (
        <>
          {report.error_count > 0 ? <Notice tone="bad" title={`${plural(report.error_count, "row")} of ${report.rows} need fixing`}>Correct them in your file and choose it again. Nothing has been imported.</Notice> : <Notice tone="good" title={`All ${plural(report.valid, "row")} look right`}>Check the first few below, then import.</Notice>}
          {report.ignored_columns.length > 0 && <Notice tone="warn">These columns will be ignored: {report.ignored_columns.join(", ")}.</Notice>}
          {report.errors.length > 0 && (
            <table className="grid-table" aria-label="Problems">
              <thead><tr><th>Row</th><th>Problem</th></tr></thead>
              <tbody>{report.errors.slice(0, 50).map((e) => <tr key={e.row}><td className="tabular-nums">{e.row}</td><td>{Object.entries(e.problems).map(([k, v]) => <p key={k}><span className="font-medium">{k}:</span> {v}</p>)}</td></tr>)}</tbody>
            </table>
          )}
          {!report.error_count && (
            <>
              <div className="overflow-x-auto"><table className="grid-table" aria-label="Preview"><thead><tr>{Object.keys(report.preview[0]?.values ?? {}).slice(0, 5).map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{report.preview.slice(0, 5).map((p) => <tr key={p.row}>{Object.values(p.values).slice(0, 5).map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div>
              <Button look="primary" busy={commit.isPending} onClick={() => commit.mutate()}>Import {plural(report.valid, noun)}</Button>
            </>
          )}
        </>
      )}
    </div>
  );
}
