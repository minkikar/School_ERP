import { useQuery } from "@tanstack/react-query";
import type { ButtonHTMLAttributes, ComponentProps, ReactNode } from "react";
import { Link } from "react-router";
import { type ApiError, api } from "../lib/api";
import { initials, words } from "../lib/format";
import { CaretLeft, CaretRight, CheckCircle, Clock, Info, Prohibit, WarningCircle, XCircle } from "./icons";

export const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ");

export type Tone = "good" | "warn" | "bad" | "note" | "plain";
type Look = "primary" | "plain" | "quiet" | "danger";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { look?: Look; small?: boolean; icon?: ReactNode; busy?: boolean };

export function Button({ look = "plain", small, icon, busy, children, className, disabled, type = "button", ...rest }: ButtonProps) {
  return (
    <button type={type} disabled={disabled || busy} aria-busy={busy || undefined} className={cx("btn", `btn-${look}`, small && "btn-sm", className)} {...rest}>
      {busy ? <Spinner /> : icon}
      {children}
    </button>
  );
}

/** Icon-only buttons always need a name for screen readers; it is also the tooltip. */
export function IconButton({ label, icon, look = "quiet", small, ...rest }: Omit<ButtonProps, "children"> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} className={cx("btn btn-icon", `btn-${look}`, small && "btn-sm")} {...rest}>
      {icon}
    </button>
  );
}

export function LinkButton({ look = "plain", small, icon, children, className, ...rest }: ComponentProps<typeof Link> & { look?: Look; small?: boolean; icon?: ReactNode }) {
  return (
    <Link className={cx("btn", `btn-${look}`, small && "btn-sm", className)} {...rest}>
      {icon}
      {children}
    </Link>
  );
}

export function TextLink({ className, ...rest }: ComponentProps<typeof Link>) {
  return <Link className={cx("font-medium text-brand underline decoration-brand/35 underline-offset-[3px] hover:decoration-brand", className)} {...rest} />;
}

export const Spinner = () => <span aria-hidden className="inline-block size-4 animate-spin rounded-full border-2 border-current border-r-transparent" />;

// State ------------------------------------------------------------------------------------------------------

const TONES: Record<Tone, string> = {
  good: "bg-good-wash text-good",
  warn: "bg-warn-wash text-warn",
  bad: "bg-bad-wash text-bad",
  note: "bg-note-wash text-note",
  plain: "bg-panel text-soft",
};
const ICONS = { good: CheckCircle, warn: Clock, bad: XCircle, note: Info, plain: Prohibit };

export function Tag({ tone = "plain", children, icon = true }: { tone?: Tone; children: ReactNode; icon?: boolean }) {
  const Icon = ICONS[tone];
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-sm px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", TONES[tone])}>
      {icon && tone !== "plain" && <Icon aria-hidden size={14} weight="bold" />}
      {children}
    </span>
  );
}

const STATUS: Record<string, Tone> = {};
const fill = (tone: Tone, names: string) => names.split(" ").forEach((name) => (STATUS[name] = tone));
fill("good", "active present paid approved published verified enrolled completed received graded done sent available qualified pass matched resolved returned_on attended used current handed_in in_use won ready");
fill("warn", "pending partial late half_day submitted under_review documents_pending assessment waitlisted requested scheduled in_progress past_due trialing waiting review marks_entry partially_received draft_pending due to_do compartment probation issued reserved out invited queued maintenance on_leave");
fill("bad", "absent rejected overdue failed cancelled suspended bounced lost damaged fail missing revoked urgent high expired left");
fill("note", "open new contacted visited applied ordered returned simulated arrived registered leave retained promoted info");

/** A status word with its colour and shape. The wording carries the meaning; colour only helps. */
export function Status({ value, label }: { value: string | null | undefined; label?: string }) {
  if (!value) return <span className="text-faint">–</span>;
  return <Tag tone={STATUS[value] ?? "plain"}>{label ?? words(value)}</Tag>;
}

// People -----------------------------------------------------------------------------------------------------

const HUES = ["#1f4d3f", "#7a4a12", "#2a5089", "#7d3557", "#4d5a24", "#5a3f7a"];

export function Avatar({ name, fileId, size = 32 }: { name: string; fileId?: string | null; size?: number }) {
  const { data: url } = useStoredUrl(fileId);
  const hue = HUES[[...name].reduce((sum, letter) => sum + letter.charCodeAt(0), 0) % HUES.length];
  if (url) return <img src={url} alt="" width={size} height={size} className="flex-none rounded-full object-cover" style={{ width: size, height: size }} />;
  return (
    <span aria-hidden className="inline-flex flex-none items-center justify-center rounded-full font-semibold text-white" style={{ width: size, height: size, background: hue, fontSize: size * 0.38 }}>
      {initials(name)}
    </span>
  );
}

/** A short-lived link to a stored image or document. */
export function useStoredUrl(fileId: string | null | undefined) {
  return useQuery<string, ApiError>({
    queryKey: ["file-link", fileId],
    queryFn: async () => (await api.get<{ url: string }>(`/files/${fileId}/link`)).url,
    enabled: Boolean(fileId),
    staleTime: 240_000,
    refetchInterval: 270_000,
    retry: false,
  });
}

export function Person({ name, detail, fileId, size = 34 }: { name: string; detail?: ReactNode; fileId?: string | null; size?: number }) {
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      <Avatar name={name} fileId={fileId} size={size} />
      <span className="min-w-0">
        <span className="block truncate font-medium">{name}</span>
        {detail && <span className="block truncate text-xs text-soft">{detail}</span>}
      </span>
    </span>
  );
}

// Loading, empty and error -------------------------------------------------------------------------------------

export function Loading({ rows = 5, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" aria-label="Loading" className={cx("space-y-3 p-4", className)}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton h-5" style={{ width: `${92 - ((i * 17) % 38)}%` }} />
      ))}
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="px-4 py-9 text-center">
      <p className="text-base font-semibold">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-[46ch] text-soft">{children}</p>}
      {action && <div className="mt-4 flex justify-center gap-2">{action}</div>}
    </div>
  );
}

export function Failed({ error, retry }: { error: ApiError; retry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 px-4 py-6">
      <WarningCircle aria-hidden size={22} className="text-bad" weight="bold" />
      <p className="min-w-0 flex-1">{error.message}</p>
      {retry && error.status !== 403 && <Button small onClick={retry}>Try again</Button>}
    </div>
  );
}

/** Loading, failed or ready, in one place, so no screen forgets a state. */
export function Load<T>({ query, rows, children }: { query: { data: T | undefined; error: ApiError | null; refetch: () => unknown }; rows?: number; children: (data: T) => ReactNode }) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <Failed error={query.error} retry={() => void query.refetch()} />;
  return <Loading rows={rows} />;
}

export function Notice({ tone = "note", title, children, action }: { tone?: Tone; title?: string; children?: ReactNode; action?: ReactNode }) {
  const Icon = ICONS[tone];
  return (
    <div className={cx("flex flex-wrap items-start gap-x-3 gap-y-2 rounded-md px-3.5 py-3", TONES[tone])}>
      <Icon aria-hidden size={20} weight="bold" className="mt-px flex-none" />
      <div className="min-w-0 flex-1 text-ink">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="max-w-[75ch]">{children}</div>}
      </div>
      {action}
    </div>
  );
}

// Facts and figures ---------------------------------------------------------------------------------------------

export function Facts({ items, columns = 2 }: { items: [string, ReactNode][]; columns?: 1 | 2 | 3 }) {
  return (
    <dl className={cx("grid gap-x-8 gap-y-3 px-4 py-4", columns === 2 && "sm:grid-cols-2", columns === 3 && "sm:grid-cols-2 lg:grid-cols-3")}>
      {items.map(([label, value]) => (
        <div key={label} className="min-w-0">
          <dt className="text-xs text-soft">{label}</dt>
          <dd className="mt-0.5 font-medium break-words">{value === null || value === undefined || value === "" ? <span className="font-normal text-faint">Not recorded</span> : value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A row of related numbers sharing one line, rather than a box around each. */
export function Figures({ items }: { items: { label: string; value: ReactNode; detail?: ReactNode; to?: string }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-y-5 px-4 py-4 sm:flex sm:flex-wrap sm:gap-x-12">
      {items.map(({ label, value, detail, to }) => (
        <div key={label} className="min-w-0">
          <dt className="text-xs text-soft">{label}</dt>
          <dd className="mt-0.5 text-xl font-semibold">{to ? <Link to={to} className="decoration-brand/40 underline-offset-4 hover:underline">{value}</Link> : value}</dd>
          {detail && <dd className="text-xs text-soft">{detail}</dd>}
        </div>
      ))}
    </dl>
  );
}

export function Meter({ value, label, tone = "good" }: { value: number; label: string; tone?: Tone }) {
  const fillColor = { good: "bg-chart-1", warn: "bg-chart-2", bad: "bg-bad", note: "bg-chart-3", plain: "bg-faint" }[tone];
  return (
    <div role="meter" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100} aria-label={label} className="h-2 w-full overflow-hidden rounded-full bg-panel">
      <div className={cx("h-full rounded-full", fillColor)} style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  );
}

export function Pager({ page, pages, total, onPage, noun = "record" }: { page: number; pages: number; total: number; onPage: (page: number) => void; noun?: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule px-4 py-2.5 text-xs text-soft">
      <span>
        {total.toLocaleString("en-IN")} {total === 1 ? noun : `${noun}s`}
      </span>
      {pages > 1 && (
        <span className="flex items-center gap-1">
          <IconButton small label="Previous page" icon={<CaretLeft size={16} />} disabled={page <= 1} onClick={() => onPage(page - 1)} />
          <span className="px-1 tabular-nums">
            {page} of {pages}
          </span>
          <IconButton small label="Next page" icon={<CaretRight size={16} />} disabled={page >= pages} onClick={() => onPage(page + 1)} />
        </span>
      )}
    </div>
  );
}
