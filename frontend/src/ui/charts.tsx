import { type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { dayMonth } from "../lib/format";
import { cx } from "./basic";

const COLORS = ["var(--color-chart-1)", "var(--color-chart-2)", "var(--color-chart-3)", "var(--color-chart-4)"];

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const watch = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Round axis steps: 1, 2 or 5 times a power of ten. */
function ticks(low: number, high: number, wanted = 4): number[] {
  const span = high - low || 1;
  const power = 10 ** Math.floor(Math.log10(span / wanted));
  const step = [1, 2, 5, 10].map((n) => n * power).find((s) => span / s <= wanted) ?? power * 10;
  const start = Math.floor(low / step) * step;
  const out = [];
  for (let value = start; value <= high + step * 0.999; value += step) out.push(Number(value.toFixed(6)));
  return out;
}

type Point = { x: string; [series: string]: any };
type Series = { key: string; label: string };
type ChartProps = {
  data: Point[];
  series: Series[];
  format: (value: number) => string;
  /** Shorter form for the axis. */
  axis?: (value: number) => string;
  xLabel?: (x: string) => string;
  height?: number;
  label: string;
  from?: number;
  to?: number;
  /** A named limit, drawn dashed. */
  limit?: { value: number; label: string };
  shape?: "line" | "column";
};

/** Lines or columns over time, with a crosshair, keyboard reading, and the same numbers as a table. */
export function TimeChart({ data, series, format, axis = format, xLabel = dayMonth, height = 210, label, from, to, limit, shape = "line" }: ChartProps) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const values = data.flatMap((d) => series.map((s) => d[s.key])).filter((v): v is number => typeof v === "number");
  if (!values.length) return <p className="px-4 py-8 text-center text-soft">No figures for this period yet.</p>;

  const top = Math.max(...values, limit?.value ?? -Infinity);
  const marks = ticks(from ?? (shape === "column" ? 0 : Math.min(...values, limit?.value ?? Infinity)), to ?? top);
  const [low, high] = [marks[0], marks[marks.length - 1]];
  const pad = { left: Math.max(...marks.map((m) => axis(m).length)) * 7.2 + 12, right: shape === "line" ? 54 : 10, top: 12, bottom: 26 };
  const inner = Math.max(10, width - pad.left - pad.right);
  const slot = inner / data.length;
  const x = (i: number) => pad.left + (shape === "column" ? slot * (i + 0.5) : data.length === 1 ? inner / 2 : (inner * i) / (data.length - 1));
  const y = (v: number) => pad.top + (height - pad.top - pad.bottom) * (1 - (v - low) / (high - low || 1));
  const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(inner / 74))));
  const move = (event: PointerEvent<SVGSVGElement>) => {
    const position = event.clientX - event.currentTarget.getBoundingClientRect().left - pad.left;
    setAt(Math.min(data.length - 1, Math.max(0, shape === "column" ? Math.floor(position / slot) : Math.round((position / inner) * (data.length - 1)))));
  };
  const bar = Math.min(24, Math.max(2, slot - 2));

  return (
    <figure className="px-4 pb-3">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        {series.length > 1 ? <Legend items={series.map((s, i) => ({ label: s.label, color: COLORS[i] }))} /> : <span />}
        <button type="button" className="rounded-sm px-1.5 py-1 text-xs font-medium text-soft hover:bg-panel hover:text-ink no-print" onClick={() => setTable(!table)}>
          {table ? "Show chart" : "Show as table"}
        </button>
      </div>
      {table ? (
        <div className="max-h-72 overflow-y-auto">
          <table className="grid-table" aria-label={label}>
            <thead><tr><th>Date</th>{series.map((s) => <th key={s.key} className="num">{s.label}</th>)}</tr></thead>
            <tbody>{[...data].reverse().map((d) => <tr key={d.x}><td>{xLabel(d.x)}</td>{series.map((s) => <td key={s.key} className="num">{typeof d[s.key] === "number" ? format(d[s.key]) : "–"}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : (
        <div ref={ref} className="relative">
          {width > 0 && (
            <svg
              width={width} height={height} role="img" tabIndex={0}
              aria-label={`${label}. ${series.map((s) => `${s.label}: latest ${format([...data].reverse().find((d) => typeof d[s.key] === "number")?.[s.key] ?? 0)}`).join(". ")}. Use the arrow keys to read each point.`}
              onPointerMove={move} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
              onKeyDown={(event) => {
                if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
                event.preventDefault();
                setAt((i) => Math.min(data.length - 1, Math.max(0, (i ?? data.length) + (event.key === "ArrowRight" ? 1 : -1))));
              }}
              className="block touch-pan-y text-[12px]"
            >
              {marks.map((m) => (
                <g key={m}>
                  <line x1={pad.left} x2={width - pad.right} y1={y(m)} y2={y(m)} stroke="var(--color-rule)" />
                  <text x={pad.left - 8} y={y(m) + 4} textAnchor="end" fill="var(--color-soft)" className="tabular-nums">{axis(m)}</text>
                </g>
              ))}
              {data.map((d, i) => i % every === 0 && <text key={d.x} x={x(i)} y={height - 7} textAnchor="middle" fill="var(--color-soft)">{xLabel(d.x)}</text>)}
              {shape === "column" && data.map((d, i) => d[series[0].key] > 0 && <path key={d.x} d={column(x(i) - bar / 2, y(d[series[0].key]), bar, y(low))} fill={COLORS[0]} opacity={at === null || at === i ? 1 : 0.45} />)}
              {limit && (
                <g>
                  <line x1={pad.left} x2={width - pad.right} y1={y(limit.value)} y2={y(limit.value)} stroke="var(--color-soft)" strokeWidth={1.5} strokeDasharray="6 4" />
                  <text x={pad.left + 4} y={y(limit.value) - 5} fill="var(--color-soft)">{limit.label}</text>
                </g>
              )}
              {shape === "line" && series.map((s, n) => {
                const points = data.map((d, i) => [d[s.key], i] as const).filter(([v]) => typeof v === "number");
                const path = points.map(([v, i], k) => `${k ? "L" : "M"}${x(i)} ${y(v)}`).join("");
                const [lastValue, lastIndex] = points[points.length - 1] ?? [];
                return (
                  <g key={s.key}>
                    {series.length === 1 && points.length > 1 && <path d={`${path}L${x(points[points.length - 1][1])} ${y(low)}L${x(points[0][1])} ${y(low)}Z`} fill={COLORS[n]} opacity={0.1} />}
                    <path d={path} fill="none" stroke={COLORS[n]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                    {lastValue !== undefined && at === null && (
                      <>
                        <circle cx={x(lastIndex)} cy={y(lastValue)} r={4.5} fill={COLORS[n]} stroke="var(--color-paper)" strokeWidth={2} />
                        <text x={x(lastIndex) + 9} y={y(lastValue) + 4} fill="var(--color-ink)" fontWeight={600}>{axis(lastValue)}</text>
                      </>
                    )}
                  </g>
                );
              })}
              {at !== null && shape === "line" && (
                <g>
                  <line x1={x(at)} x2={x(at)} y1={pad.top} y2={height - pad.bottom} stroke="var(--color-faint)" />
                  {series.map((s, n) => typeof data[at][s.key] === "number" && <circle key={s.key} cx={x(at)} cy={y(data[at][s.key])} r={4.5} fill={COLORS[n]} stroke="var(--color-paper)" strokeWidth={2} />)}
                </g>
              )}
            </svg>
          )}
          {at !== null && (
            <div role="status" className="pointer-events-none absolute top-1 z-10 rounded-md border border-line bg-paper px-2.5 py-1.5 text-xs whitespace-nowrap shadow-float" style={x(at) > width / 2 ? { right: width - x(at) + 12 } : { left: x(at) + 12 }}>
              <p className="font-semibold">{xLabel(data[at].x)}</p>
              {series.map((s, n) => (
                <p key={s.key} className="flex items-center gap-1.5">
                  <Key color={COLORS[n]} /> {series.length > 1 && <span className="text-soft">{s.label}</span>}
                  <span className="ml-auto pl-2 font-semibold tabular-nums">{typeof data[at][s.key] === "number" ? format(data[at][s.key]) : "No record"}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </figure>
  );
}

/** Rounded at the data end, square on the baseline. */
function column(x: number, top: number, width: number, base: number): string {
  const r = Math.min(4, width / 2, base - top);
  return `M${x} ${base}V${top + r}Q${x} ${top} ${x + r} ${top}H${x + width - r}Q${x + width} ${top} ${x + width} ${top + r}V${base}Z`;
}

const Key = ({ color }: { color: string }) => <span aria-hidden className="inline-block size-2.5 flex-none rounded-[2px]" style={{ background: color }} />;

export const Legend = ({ items }: { items: { label: string; color: string; value?: ReactNode }[] }) => (
  <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
    {items.map((item) => (
      <li key={item.label} className="flex items-center gap-1.5">
        <Key color={item.color} /> {item.label} {item.value !== undefined && <span className="font-semibold tabular-nums">{item.value}</span>}
      </li>
    ))}
  </ul>
);

/** Ranked amounts. Every bar carries its name and number as text, so it reads without the colour. */
export function Bars({ rows, format, max, label }: { rows: { label: string; value: number; note?: string; tone?: "bad" }[]; format: (value: number) => string; max?: number; label: string }) {
  if (!rows.length) return <p className="px-4 py-8 text-center text-soft">No figures yet.</p>;
  const top = max ?? Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul aria-label={label} className="space-y-2.5 px-4 pt-1 pb-4">
      {rows.map((row) => (
        <li key={row.label} title={row.note}>
          <div className="mb-1 flex justify-between gap-3 text-xs">
            <span className="min-w-0 truncate">{row.label}{row.note && <span className="text-soft">, {row.note}</span>}</span>
            <span className="font-semibold tabular-nums">{format(row.value)}</span>
          </div>
          <div aria-hidden className="h-2">
            <div className={cx("h-full rounded-r-[4px]", row.tone === "bad" ? "bg-bad" : "bg-chart-1")} style={{ width: `${Math.max(row.value > 0 ? 0.6 : 0, (row.value / top) * 100)}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One whole split into parts, with the parts named underneath. */
export function Split({ parts, label, format = String }: { parts: { label: string; value: number; color?: string }[]; label: string; format?: (value: number) => string }) {
  const total = parts.reduce((sum, p) => sum + p.value, 0);
  const shown = parts.map((p, i) => ({ ...p, color: p.color ?? COLORS[i % COLORS.length] })).filter((p) => p.value > 0);
  return (
    <figure className="px-4 pt-1 pb-4" aria-label={`${label}: ${parts.map((p) => `${p.label} ${format(p.value)}`).join(", ")}`}>
      <div className="mb-2.5 flex h-2.5 gap-[2px] overflow-hidden rounded-full bg-panel">
        {shown.map((p) => <span key={p.label} title={`${p.label}: ${format(p.value)}`} style={{ width: `${(p.value / total) * 100}%`, background: p.color }} />)}
      </div>
      <Legend items={parts.map((p, i) => ({ label: p.label, color: p.color ?? COLORS[i % COLORS.length], value: format(p.value) }))} />
    </figure>
  );
}
