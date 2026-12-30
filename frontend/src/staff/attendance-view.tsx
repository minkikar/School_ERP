import type { Row } from "../lib/api";
import { addDays, monthYear, percent, plural, weekday, words } from "../lib/format";
import { Empty, Figures, cx } from "../ui/basic";

export const MARKS: [value: string, label: string, letter: string][] = [["present", "Present", "P"], ["absent", "Absent", "A"], ["late", "Late", "L"], ["half_day", "Half day", "H"], ["leave", "On leave", "E"]];
export const MARK_LOOK: Record<string, string> = {
  present: "bg-good-wash text-good",
  absent: "bg-bad text-white",
  late: "bg-warn-wash text-warn",
  half_day: "bg-warn-wash text-warn",
  leave: "bg-note-wash text-note",
};
const letter = Object.fromEntries(MARKS.map(([value, , l]) => [value, l]));

/** One small calendar for each month. Absences stand out; ordinary days stay quiet. */
export function AttendanceMonths({ data }: { data: Row }) {
  const { summary, records = [] } = data;
  if (!records.length) return <Empty title="Attendance hasn't been marked yet" />;
  const marks = new Map<string, Row>(records.map((r: Row) => [r.date, r]));
  const months = [...new Set<string>(records.map((r: Row) => r.date.slice(0, 7)))].sort().reverse();
  return (
    <>
      <Figures items={[
        { label: "Attendance", value: percent(summary.percent), detail: plural(summary.days, "day") + " marked" }, { label: "Absent", value: summary.absent },
        { label: "Late", value: summary.late }, { label: "On leave", value: summary.leave }, { label: "Half days", value: summary.half_day },
      ]} />
      <ul className="flex flex-wrap gap-x-4 gap-y-1 px-4 text-xs">{MARKS.map(([value, label, l]) => <li key={value} className="flex items-center gap-1.5"><span className={cx("inline-flex size-5 items-center justify-center rounded-sm font-semibold", MARK_LOOK[value])}>{l}</span>{label}</li>)}</ul>
      <div className="grid gap-x-8 gap-y-6 px-4 py-5 sm:grid-cols-2 lg:grid-cols-3">
        {months.map((month) => <Month key={month} month={month} marks={marks} />)}
      </div>
    </>
  );
}

function Month({ month, marks }: { month: string; marks: Map<string, Row> }) {
  const first = `${month}-01`;
  const length = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate();
  const offset = (new Date(`${first}T12:00:00Z`).getUTCDay() + 6) % 7;
  const days = Array.from({ length }, (_, i) => addDays(first, i));
  return (
    <section aria-label={monthYear(first)}>
      <h3 className="mb-1.5">{monthYear(first)}</h3>
      <div className="grid grid-cols-7 gap-1 text-center text-xs">
        {[0, 1, 2, 3, 4, 5, 6].map((d) => <span key={d} aria-hidden className="text-faint">{weekday(addDays("2024-01-01", d))[0]}</span>)}
        {days.map((day, i) => {
          const mark = marks.get(day);
          return (
            <span key={day} style={i === 0 ? { gridColumnStart: offset + 1 } : undefined} title={mark ? `${words(mark.status)}${mark.note ? `. ${mark.note}` : ""}` : undefined} className={cx("relative flex h-9 items-center justify-center rounded-sm tabular-nums", mark ? MARK_LOOK[mark.status] : "text-faint", mark && mark.status !== "present" && "font-semibold")}>
              {Number(day.slice(8))}
              {mark && mark.status !== "present" && <span className="absolute right-1 bottom-0 text-[10px] leading-3.5">{letter[mark.status]}</span>}
              {mark && <span className="sr-only">{words(mark.status)}</span>}
            </span>
          );
        })}
      </div>
    </section>
  );
}
