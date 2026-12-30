import { zodResolver } from "@hookform/resolvers/zod";
import { type ComponentProps, type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { type Control, Controller, type FieldValues, type UseFormReturn, useForm, useWatch } from "react-hook-form";
import { z } from "zod";
import { ApiError, type Row, api } from "../lib/api";
import { useApi, useDebounced } from "../lib/data";
import type { LookupTable } from "../lib/names";
import { fromLocalInput, toLocalInput, toPaise, words } from "../lib/format";
import { Button, IconButton, Spinner, cx } from "./basic";
import { MagnifyingGlass, Paperclip, X } from "./icons";

export type Kind =
  | "text" | "long_text" | "email" | "phone" | "url" | "password" | "integer" | "decimal" | "money" | "boolean" | "date" | "datetime" | "time"
  | "month" | "choice" | "reference" | "references" | "checks" | "weekday" | "file" | "color";
type Choice = string | [value: string, label: string];

export type FieldSpec = {
  name: string;
  label: string;
  kind?: Kind;
  required?: boolean;
  choices?: Choice[];
  /** For a reference: which list to search. */
  reference?: LookupTable;
  /** Limits a reference to rows whose column matches another field, such as sections of the chosen class. */
  within?: { column: string; field: string };
  /** For a file: what it is for. */
  fileKind?: string;
  accept?: string;
  help?: string;
  placeholder?: string;
  max_length?: number;
  min?: number | string;
  max?: number | string;
  default?: unknown;
  half?: boolean;
  autoComplete?: string;
  when?: (values: Row) => boolean;
};

export const WEEKDAYS: Choice[] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((day, i) => [String(i), day]);
const pair = (choice: Choice): [string, string] => (Array.isArray(choice) ? choice : [choice, words(choice)]);

// Validation and conversion --------------------------------------------------------------------------------------

const REQUIRED = "This is required.";
const PHONE = /^\+?[0-9][0-9 -]{7,17}$/;

function rule(field: FieldSpec): z.ZodType {
  const { kind = "text", required, max_length: longest, min, max } = field;
  if (kind === "boolean") return z.boolean().optional();
  if (kind === "references" || kind === "checks") return required ? z.array(z.string()).min(1, REQUIRED) : z.array(z.string()).optional();
  const check = (test: (value: string) => boolean, message: string) => z.string().refine((value) => value === "" || test(value), message);
  let schema: z.ZodType<string>;
  if (kind === "email") schema = check((v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v), "Enter an email address like name@school.in.");
  else if (kind === "phone") schema = check((v) => PHONE.test(v), "Enter a phone number with 8 to 15 digits.");
  else if (kind === "url") schema = check((v) => /^https?:\/\/.+/.test(v), "Start with https://");
  else if (kind === "integer") schema = check((v) => /^-?\d+$/.test(v), "Enter a whole number.");
  else if (kind === "decimal") schema = check((v) => /^-?\d+(\.\d+)?$/.test(v), "Enter a number.");
  else if (kind === "money") schema = check((v) => toPaise(v) !== null, "Enter an amount in rupees, like 1250.50.");
  else schema = z.string().max(longest ?? 20_000, `Use at most ${longest ?? 20_000} characters.`);
  if (typeof min === "number") schema = schema.refine((v) => v === "" || Number(v) >= min, `Must be ${min} or more.`);
  if (typeof max === "number") schema = schema.refine((v) => v === "" || Number(v) <= max, `Must be ${max} or less.`);
  return required ? schema.refine((v) => v.trim() !== "", REQUIRED) : schema;
}

function toInput(field: FieldSpec, value: unknown): unknown {
  const { kind = "text" } = field;
  if (kind === "boolean") return Boolean(value);
  if (kind === "references" || kind === "checks") return Array.isArray(value) ? value.map(String) : [];
  if (value === null || value === undefined) return "";
  if (kind === "money") return String(Number(value) / 100);
  if (kind === "datetime") return toLocalInput(String(value));
  if (kind === "time") return String(value).slice(0, 5);
  if (kind === "month") return String(value).slice(0, 7);
  return String(value);
}

function toValue(field: FieldSpec, value: any): unknown {
  const { kind = "text" } = field;
  if (kind === "boolean" || kind === "references") return value ?? (kind === "boolean" ? false : []);
  if (kind === "checks") return field.choices === WEEKDAYS ? (value ?? []).map(Number) : (value ?? []);
  if (value === "") return kind === "text" || kind === "long_text" ? "" : null;
  if (kind === "integer" || kind === "decimal" || kind === "weekday") return Number(value);
  if (kind === "money") return toPaise(value);
  if (kind === "datetime") return fromLocalInput(value);
  if (kind === "month") return `${value}-01`;
  return value;
}

// Building blocks ---------------------------------------------------------------------------------------------

export function Field({ label, error, help, required, children, className }: { label: string; error?: string; help?: string; required?: boolean; children: (ids: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode; className?: string }) {
  const id = useId();
  const note = error ?? help;
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
        {required === false && <span className="ml-1.5 text-xs font-normal text-faint">Optional</span>}
      </label>
      {children({ id, "aria-describedby": note ? `${id}-note` : undefined, "aria-invalid": error ? true : undefined })}
      {note && (
        <p id={`${id}-note`} role={error ? "alert" : undefined} className={cx("mt-1 text-xs", error ? "font-medium text-bad" : "text-soft")}>
          {note}
        </p>
      )}
    </div>
  );
}

export const Input = ({ className, ...rest }: ComponentProps<"input">) => <input className={cx("control", className)} {...rest} />;
export const Textarea = ({ className, ...rest }: ComponentProps<"textarea">) => <textarea className={cx("control", className)} {...rest} />;

export function Select({ choices, empty, className, ...rest }: ComponentProps<"select"> & { choices: Choice[]; empty?: string }) {
  return (
    <select className={cx("control", className)} {...rest}>
      {empty !== undefined && <option value="">{empty}</option>}
      {choices.map(pair).map(([value, label]) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
    </select>
  );
}

export function Tick({ label, help, className, ...rest }: ComponentProps<"input"> & { label: ReactNode; help?: string }) {
  return (
    <label className={cx("flex items-start gap-2.5 py-1", className)}>
      <input type="checkbox" className="tick mt-0.5" {...rest} />
      <span>
        {label}
        {help && <span className="block text-xs text-soft">{help}</span>}
      </span>
    </label>
  );
}

export function SearchBox({ value, onChange, label, className }: { value: string; onChange: (value: string) => void; label: string; className?: string }) {
  const [text, setText] = useState(value);
  const settled = useDebounced(text);
  const latest = useRef(onChange);
  latest.current = onChange;
  useEffect(() => {
    if (settled !== value) latest.current(settled);
    // Only a settled change is reported; the parent's own updates must not echo back.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);
  return (
    <div className={cx("relative", className)}>
      <MagnifyingGlass aria-hidden size={17} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint" />
      <input type="search" aria-label={label} placeholder={label} value={text} onChange={(event) => setText(event.target.value)} className="control !pl-8.5" />
    </div>
  );
}

type Option = { id: string; label: string; detail?: string };

/** Search-as-you-type picker for a record in another list. */
export function Lookup({ table, value, onChange, within, placeholder = "Search…", disabled, ...aria }: { table: LookupTable; value: string; onChange: (id: string, label: string) => void; within?: { column: string; id: string }; placeholder?: string; disabled?: boolean; id?: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const list = useId();
  const search = useDebounced(text, 180);
  const parent = within ? { parent: within.column, parent_id: within.id } : {};
  const { data: chosen } = useApi<Option[]>(value ? `/lookups/${table}` : null, { ids: value });
  const { data: options = [], isFetching } = useApi<Option[]>(open && !disabled ? `/lookups/${table}` : null, { q: search, ...parent }, { keep: true });
  const label = chosen?.find((o) => o.id === value)?.label ?? "";
  const pick = (option: Option) => {
    onChange(option.id, option.label);
    setOpen(false);
    setText("");
  };
  return (
    <div className="relative" onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setOpen(false)}>
      <input
        {...aria}
        role="combobox"
        aria-expanded={open}
        aria-controls={list}
        aria-activedescendant={open && options[active] ? `${list}-${active}` : undefined}
        autoComplete="off"
        className="control pr-9"
        disabled={disabled}
        placeholder={label || placeholder}
        value={open ? text : label}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onChange={(event) => {
          setText(event.target.value);
          setActive(0);
          setOpen(true);
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") setActive((n) => Math.min(n + 1, options.length - 1));
          else if (event.key === "ArrowUp") setActive((n) => Math.max(n - 1, 0));
          else if (event.key === "Enter" && open && options[active]) pick(options[active]);
          else if (event.key === "Escape" && open) {
            event.stopPropagation();
            setOpen(false);
          } else return;
          event.preventDefault();
        }}
      />
      {value && !disabled && !open && (
        <button type="button" aria-label="Clear" onClick={() => onChange("", "")} className="absolute top-1/2 right-1 -translate-y-1/2 rounded-sm p-1.5 text-soft hover:bg-panel">
          <X size={15} />
        </button>
      )}
      {open && (
        <ul id={list} role="listbox" className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-md border border-line bg-paper py-1 shadow-float">
          {options.map((option, index) => (
            <li
              key={option.id}
              id={`${list}-${index}`}
              role="option"
              aria-selected={option.id === value}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(option)}
              onMouseEnter={() => setActive(index)}
              className={cx("cursor-pointer px-3 py-1.5", index === active && "bg-brand-wash", option.id === value && "font-semibold")}
            >
              {option.label}
              {option.detail && <span className="block text-xs font-normal text-soft">{option.detail}</span>}
            </li>
          ))}
          {!options.length && <li className="px-3 py-1.5 text-soft">{isFetching ? "Searching…" : "Nothing matches"}</li>}
        </ul>
      )}
    </div>
  );
}

function References({ table, value, onChange, within, id }: { table: LookupTable; value: string[]; onChange: (ids: string[]) => void; within?: { column: string; id: string }; id?: string }) {
  const { data: chosen } = useApi<Option[]>(value.length ? `/lookups/${table}` : null, { ids: value }, { keep: true });
  return (
    <div>
      <Lookup id={id} table={table} value="" within={within} placeholder="Add…" onChange={(next) => next && !value.includes(next) && onChange([...value, next])} />
      {value.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-1.5">
          {value.map((item) => {
            const label = chosen?.find((o) => o.id === item)?.label ?? "…";
            return (
              <li key={item} className="inline-flex items-center gap-1 rounded-sm bg-panel py-0.5 pr-0.5 pl-2 text-xs font-medium">
                {label}
                <button type="button" aria-label={`Remove ${label}`} onClick={() => onChange(value.filter((v) => v !== item))} className="rounded-sm p-1 hover:bg-line">
                  <X size={12} />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export function Checks({ choices, value, onChange, label }: { choices: Choice[]; value: string[]; onChange: (values: string[]) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-x-5 gap-y-1">
      {choices.map(pair).map(([key, text]) => (
        <Tick key={key} label={text} checked={value.includes(key)} onChange={(event) => onChange(event.target.checked ? [...value, key] : value.filter((v) => v !== key))} />
      ))}
    </div>
  );
}

export type Uploaded = { id: string; name: string; size: number; mime: string };

export function FilePick({ kind, onUploaded, label = "Choose a file", accept, id }: { kind: string; onUploaded: (file: Uploaded) => void; label?: string; accept?: string; id?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<{ busy: boolean; error?: string }>({ busy: false });
  return (
    <div>
      <input
        ref={input}
        id={id}
        type="file"
        accept={accept}
        className="sr-only"
        onChange={async (event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          setState({ busy: true });
          try {
            onUploaded(await api.upload<Uploaded>("/files", file, { kind }));
            setState({ busy: false });
          } catch (error) {
            const failure = error as ApiError;
            setState({ busy: false, error: failure.fields?.file ?? failure.message });
          }
        }}
      />
      <Button icon={<Paperclip size={17} />} busy={state.busy} onClick={() => input.current?.click()}>
        {state.busy ? "Uploading…" : label}
      </Button>
      {state.error && <p role="alert" className="mt-1 text-xs font-medium text-bad">{state.error}</p>}
    </div>
  );
}

// The form engine ----------------------------------------------------------------------------------------------

function Control_({ field, form, control }: { field: FieldSpec; form: UseFormReturn<FieldValues>; control: Control<FieldValues> }) {
  const { kind = "text", name } = field;
  const error = form.formState.errors[name]?.message as string | undefined;
  const parentId = useWatch({ control, name: field.within?.field ?? "__none__" }) as string | undefined;
  const within = field.within && parentId ? { column: field.within.column, id: parentId } : undefined;
  const wide = !field.half && !["integer", "decimal", "money", "date", "time", "datetime", "month", "choice", "weekday", "phone", "boolean"].includes(kind);
  const frame = cx(wide && "sm:col-span-2");

  if (kind === "boolean") return (
    <div className={cx(frame, "self-end pb-1.5")}>
      <Tick label={field.label} help={field.help} aria-invalid={error ? true : undefined} {...form.register(name)} />
      {error && <p role="alert" className="mt-1 text-xs font-medium text-bad">{error}</p>}
    </div>
  );
  const custom = (render: (value: any, onChange: (value: any) => void, ids: Row) => ReactNode) => (
    <Field className={frame} label={field.label} error={error} help={field.help} required={field.required ? undefined : false}>
      {(ids) => <Controller control={control} name={name} render={({ field: { value, onChange } }) => <>{render(value, onChange, ids)}</>} />}
    </Field>
  );
  if (kind === "reference") return custom((value, onChange, ids) => <Lookup {...ids} table={field.reference as LookupTable} value={value ?? ""} onChange={onChange} within={within} disabled={Boolean(field.within && !parentId)} placeholder={field.within && !parentId ? "Choose the field above first" : undefined} />);
  if (kind === "references") return custom((value, onChange, ids) => <References id={ids.id} table={field.reference as LookupTable} value={value ?? []} onChange={onChange} within={within} />);
  if (kind === "checks") return custom((value, onChange) => <Checks label={field.label} choices={field.choices ?? []} value={value ?? []} onChange={onChange} />);
  if (kind === "file") return custom((value, onChange, ids) => <FileField id={ids.id} kind={field.fileKind as string} accept={field.accept} value={value} onChange={onChange} />);

  return (
    <Field className={frame} label={field.label} error={error} help={field.help} required={field.required ? undefined : false}>
      {(ids) => {
        const props = { ...ids, ...form.register(name), placeholder: field.placeholder, autoComplete: field.autoComplete };
        if (kind === "choice" || kind === "weekday") return <Select {...props} choices={kind === "weekday" ? WEEKDAYS : (field.choices ?? [])} empty={field.required && field.default !== undefined ? undefined : "Choose…"} />;
        if (kind === "long_text") return <Textarea {...props} rows={4} />;
        if (kind === "money") return <div className="relative"><span aria-hidden className="absolute top-1/2 left-2.5 -translate-y-1/2 text-soft">₹</span><Input {...props} inputMode="decimal" className="!pl-6.5 tabular-nums" /></div>;
        const type = { integer: "text", decimal: "text", datetime: "datetime-local", phone: "tel", text: "text" }[kind as string] ?? kind;
        return <Input {...props} type={type} inputMode={kind === "integer" ? "numeric" : kind === "decimal" ? "decimal" : undefined} min={field.min} max={field.max} className={kind === "color" ? "h-10 !w-24 !p-1" : undefined} />;
      }}
    </Field>
  );
}

function FileField({ kind, accept, value, onChange, id }: { kind: string; accept?: string; value: string; onChange: (id: string) => void; id?: string }) {
  const [name, setName] = useState("");
  if (value) return (
    <p className="flex items-center gap-2">
      <Paperclip size={16} aria-hidden /> {name || "File attached"}
      <IconButton small label="Remove file" icon={<X size={14} />} onClick={() => onChange("")} />
    </p>
  );
  return <FilePick id={id} kind={kind} accept={accept} onUploaded={(file) => { setName(file.name); onChange(file.id); }} />;
}

export type FormProps = {
  fields: FieldSpec[];
  values?: Row | null;
  submit: string;
  onSubmit: (values: Row) => Promise<unknown>;
  onCancel?: () => void;
  /** Sends only what changed, for editing an existing record. */
  changesOnly?: boolean;
  children?: ReactNode;
  danger?: boolean;
};

/** Draws, validates and submits a form from a list of fields, and puts the server's field errors in place. */
export function Form({ fields, values, submit, onSubmit, onCancel, changesOnly, children, danger }: FormProps) {
  const schema = useMemo(() => z.object(Object.fromEntries(fields.map((f) => [f.name, f.when ? z.any() : rule(f)]))).loose(), [fields]);
  const initial = useMemo(() => Object.fromEntries(fields.map((f) => [f.name, toInput(f, values && f.name in values ? values[f.name] : f.default)])), [fields, values]);
  const form = useForm<FieldValues>({ defaultValues: initial, resolver: zodResolver(schema as any) as any });
  const [failure, setFailure] = useState("");
  const current = useWatch({ control: form.control });
  const visible = fields.filter((f) => !f.when || f.when(current));

  const run = form.handleSubmit(async (raw) => {
    setFailure("");
    let bad = false;
    for (const field of visible.filter((f) => f.when)) {
      const checked = rule(field).safeParse(raw[field.name]);
      if (!checked.success) {
        form.setError(field.name, { message: checked.error.issues[0].message });
        bad = true;
      }
    }
    if (bad) return;
    const sent: Row = {};
    for (const field of visible) {
      if (changesOnly && !(field.name in form.formState.dirtyFields)) continue;
      const value = toValue(field, raw[field.name]);
      // On a new record an empty optional field is left out, so the server's default applies.
      if (!changesOnly && value === null && !field.required) continue;
      sent[field.name] = value;
    }
    try {
      await onSubmit(sent);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      const known = Object.entries(error.fields).filter(([name]) => visible.some((f) => f.name === name));
      known.forEach(([name, message], i) => form.setError(name, { message }, { shouldFocus: i === 0 }));
      setFailure(known.length === Object.keys(error.fields).length && known.length ? "" : error.message);
    }
  });

  return (
    <form noValidate onSubmit={(event) => { event.stopPropagation(); void run(event); }}>
      <div className="grid gap-x-4 gap-y-4 px-5 pt-1 pb-5 sm:grid-cols-2">
        {visible.map((field) => <Control_ key={field.name} field={field} form={form} control={form.control} />)}
        {children && <div className="sm:col-span-2">{children}</div>}
        {failure && <p role="alert" className="rounded-md bg-bad-wash px-3 py-2 font-medium text-bad sm:col-span-2">{failure}</p>}
      </div>
      <div className="sticky bottom-0 flex justify-end gap-2 border-t border-line bg-paper px-5 py-3">
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button type="submit" look={danger ? "danger" : "primary"} busy={form.formState.isSubmitting}>{submit}</Button>
      </div>
    </form>
  );
}

export const Working = () => <span className="inline-flex items-center gap-2 text-soft"><Spinner /> Working…</span>;
