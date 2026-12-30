import { Link, useParams } from "react-router";
import { type Row, openFile } from "../lib/api";
import { useApi, useFilters } from "../lib/data";
import { addDays, count, date, money, percent, today, words } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Load } from "../ui/basic";
import { Bars } from "../ui/charts";
import { CaretRight, DownloadSimple } from "../ui/icons";
import { Page, Sheet, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { DateRange } from "./fees";

export default function Reports() {
  const query = useApi<Row[]>("/reports");
  return (
    <Page title="Reports" intro="Live figures. Each report can be saved as Excel, CSV or PDF.">
      <Load query={query} rows={8}>
        {(rows) => (
          <div className="gap-6 md:columns-2">
            {[...new Set(rows.map((r) => r.group))].map((group) => (
              <Sheet key={group} title={group} className="mb-7 break-inside-avoid">
                <ul className="divide-y divide-rule">{rows.filter((r) => r.group === group).map((r) => <li key={r.key}><Link to={`/app/reports/${r.key}`} className="flex items-center gap-3 px-4 py-2.5 no-underline hover:bg-canvas"><span className="min-w-0 flex-1"><span className="block font-medium">{r.title}</span><span className="block text-xs text-soft">{r.about}</span></span><CaretRight aria-hidden size={14} className="text-faint" /></Link></li>)}</ul>
              </Sheet>
            ))}
          </div>
        )}
      </Load>
    </Page>
  );
}

const show = (kind: string, value: any) => {
  if (value === null || value === undefined || value === "") return "–";
  const as: Record<string, (value: any) => string> = { money, percent, date, number: count };
  return as[kind]?.(value) ?? words(String(value));
};
const NUMERIC = ["money", "percent", "number"];

export function Report() {
  const { key = "" } = useParams();
  const { can } = useSession();
  const [range, set] = useFilters({ start: addDays(today(), -90), end: today() });
  const query = useApi(`/reports/${key}`, range, { keep: true });
  return (
    <Load query={query} rows={8}>
      {(r) => (
        <Page title={r.title} intro={r.about} back={{ to: "/app/reports", label: "Reports" }} actions={can("reports.export") && <>{(["xlsx", "csv", "pdf"] as const).map((format) => <Button key={format} icon={format === "xlsx" ? <DownloadSimple size={17} /> : undefined} onClick={() => void openFile(`/reports/${key}/export`, { ...range, format })}>{format === "xlsx" ? "Excel" : format.toUpperCase()}</Button>)}</>}>
          <Sheet>
            {r.dated && <Toolbar><DateRange {...range} onChange={set} /></Toolbar>}
            {r.chart && r.rows.length > 0 && <div className="border-b border-rule pt-4"><Bars label={r.title} format={(v) => show(r.columns.find((c: Row) => c.key === r.chart[1])?.kind, v)} rows={r.rows.slice(0, 15).map((row: Row) => ({ label: show("text", row[r.chart[0]]), value: Number(row[r.chart[1]] ?? 0) }))} /></div>}
            <DataTable label={r.title} rows={r.rows} keyOf={(row) => Object.values(row).join("|")} columns={r.columns.map((c: Row) => ({ key: c.key, label: c.label, num: NUMERIC.includes(c.kind), render: (row: Row) => show(c.kind, row[c.key]) }))} empty={<Empty title="Nothing to report for these dates" />} />
          </Sheet>
        </Page>
      )}
    </Load>
  );
}
