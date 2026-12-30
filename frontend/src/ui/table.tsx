import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import type { ApiError, Row } from "../lib/api";
import { Empty, Failed, Loading, cx } from "./basic";
import { CaretDown, CaretUp } from "./icons";

export type Column<T = Row> = {
  key: string;
  label: string;
  render?: (row: T) => ReactNode;
  num?: boolean;
  /** Name to sort by. Leave out for columns that can't be sorted. */
  sort?: string;
  /** Left out on narrow screens, because the row is still clear without it. */
  minor?: boolean;
  width?: string;
};

type Props<T> = {
  columns: Column<T>[];
  rows: T[] | undefined;
  error?: ApiError | null;
  retry?: () => void;
  keyOf?: (row: T) => string;
  to?: (row: T) => string | null;
  onRow?: (row: T) => void;
  actions?: (row: T) => ReactNode;
  empty?: ReactNode;
  sort?: string;
  onSort?: (sort: string) => void;
  label: string;
  /** Stays a table on a phone, for two or three short columns. */
  compact?: boolean;
};

const show = (value: unknown): ReactNode => (value === null || value === undefined || value === "" ? <span className="text-faint">–</span> : typeof value === "boolean" ? (value ? "Yes" : "No") : (value as ReactNode));

/** A table on wide screens. On a phone each row becomes a short block with its first column as the heading. */
export function DataTable<T extends Row>({ columns, rows, error, retry, keyOf = (row) => row.id, to, onRow, actions, empty, sort, onSort, label, compact }: Props<T>) {
  const navigate = useNavigate();
  if (error && !rows) return <Failed error={error} retry={retry} />;
  if (!rows) return <Loading rows={6} />;
  if (!rows.length) return typeof empty === "object" && empty !== null ? <>{empty}</> : <Empty title={(empty as string) ?? "Nothing here yet"} />;
  const cell = (row: T, column: Column<T>) => (column.render ? column.render(row) : show(row[column.key]));
  const open = (row: T) => {
    const path = to?.(row);
    if (path) navigate(path);
    else onRow?.(row);
  };
  const clickable = Boolean(to || onRow);
  const [first, ...others] = columns;
  const heading = (row: T) => {
    const path = to?.(row);
    if (path) return <Link to={path} className="no-underline">{cell(row, first)}</Link>;
    if (onRow) return <button type="button" className="text-left" onClick={(event) => { event.stopPropagation(); onRow(row); }}>{cell(row, first)}</button>;
    return cell(row, first);
  };
  return (
    <>
      <div className={cx("overflow-x-auto", !compact && "hidden sm:block")}>
        <table className="grid-table" aria-label={label}>
          <thead>
            <tr>
              {columns.map((column) => {
                const active = sort?.replace("-", "") === column.sort && column.sort;
                const down = sort?.startsWith("-");
                return (
                  <th key={column.key} scope="col" aria-sort={active ? (down ? "descending" : "ascending") : undefined} className={cx(column.num && "num", column.minor && "hidden lg:table-cell")} style={{ width: column.width }}>
                    {column.sort && onSort ? (
                      <button type="button" className="inline-flex items-center gap-1 font-semibold hover:text-ink" onClick={() => onSort(active && !down ? `-${column.sort}` : (column.sort as string))}>
                        {column.label} {active && (down ? <CaretDown size={12} weight="bold" /> : <CaretUp size={12} weight="bold" />)}
                      </button>
                    ) : (
                      column.label
                    )}
                  </th>
                );
              })}
              {actions && <th scope="col"><span className="sr-only">Actions</span></th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={keyOf(row)} data-link={clickable || undefined} onClick={clickable ? () => open(row) : undefined}>
                <td className={cx(first.num && "num")}>{heading(row)}</td>
                {others.map((column) => (
                  <td key={column.key} className={cx(column.num && "num", column.minor && "hidden lg:table-cell")}>{cell(row, column)}</td>
                ))}
                {actions && <td className="w-px whitespace-nowrap text-right" onClick={(event) => event.stopPropagation()}>{actions(row)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!compact && <ul className="divide-y divide-rule sm:hidden" aria-label={label}>
        {rows.map((row) => (
          <li key={keyOf(row)} className="px-4 py-3" onClick={clickable ? () => open(row) : undefined}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0 text-base font-medium">{heading(row)}</div>
              {actions && <div className="flex-none" onClick={(event) => event.stopPropagation()}>{actions(row)}</div>}
            </div>
            <dl className="mt-1.5 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1">
              {others.filter((column) => !column.minor).map((column) => {
                const value = cell(row, column);
                // A cell with nothing to say takes no room here.
                return value === null ? null : (
                  <div key={column.key} className="contents">
                    <dt className="text-xs leading-[1.4rem] text-soft">{column.label}</dt>
                    <dd className="min-w-0 text-right">{value}</dd>
                  </div>
                );
              })}
            </dl>
          </li>
        ))}
      </ul>}
    </>
  );
}
