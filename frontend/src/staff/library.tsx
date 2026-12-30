import { useRef, useState } from "react";
import { type Row, api } from "../lib/api";
import { useAction, useApi, useFilters } from "../lib/data";
import { count, date, money, plural } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Empty, Figures, Load, Person, Tag, cx } from "../ui/basic";
import { Bars } from "../ui/charts";
import { Modal } from "../ui/feedback";
import { Field, Form, Input, Lookup, SearchBox, Select } from "../ui/form";
import { Menu, Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { DataTable } from "../ui/table";
import { Register } from "./register";

/** The librarian's counter comes first: scan, issue, return. */
export default function Library() {
  const { can } = useSession();
  const summary = useApi("/library/summary");
  const s = summary.data;
  return (
    <Page title="Library" aside={s && <>
      <Sheet title="Right now"><Figures items={[{ label: "On loan", value: count(s.on_loan) }, { label: "Overdue", value: <span className={cx(s.overdue > 0 && "text-bad")}>{count(s.overdue)}</span> }, { label: "Due today", value: count(s.due_today) }, { label: "Reserved", value: count(s.waiting) }]} /></Sheet>
      <Sheet title="Most borrowed"><Bars label="Most borrowed" format={(n) => plural(n, "loan")} rows={s.popular.slice(0, 6).map((p: Row) => ({ label: p.title, value: p.loans }))} /></Sheet>
    </>}>
      {can("library.circulate") && <Counter />}
      <Tabbed tabs={[
        { key: "loans", label: "On loan", count: s?.on_loan, content: () => <Loans /> },
        { key: "catalogue", label: "Catalogue", content: () => <Catalogue /> },
        { key: "reservations", label: "Reservations", count: s?.waiting, content: () => <Reservations /> },
        { key: "books", label: "Edit books", hidden: !can("library.write"), content: () => <Register resource="books" /> },
        { key: "copies", label: "Copies", hidden: !can("library.write"), content: () => <Register resource="book_copies" /> },
        { key: "categories", label: "Categories", hidden: !can("library.write"), content: () => <Register resource="book_categories" /> },
      ]} />
    </Page>
  );
}

function Counter() {
  const [who, setWho] = useState<"student" | "employee">("student");
  const [reader, setReader] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const issue = useAction(() => api.post<Row>("/library/issue", { accession_no: code.trim(), [`${who}_id`]: reader }), { done: (r) => `Issued. Due back on ${date(r.due_on)}`, onDone: () => { setCode(""); input.current?.focus(); }, quiet: true });
  return (
    <Sheet title="Issue a book" intro="Choose the reader, then scan or type the number on the book.">
      <form noValidate className="grid items-start gap-3 px-4 pt-1 pb-4 sm:grid-cols-[130px_minmax(0,1fr)_150px_auto]" onSubmit={(event) => { event.preventDefault(); setError(""); if (!reader || !code.trim()) return setError(!reader ? "Choose the reader first." : "Enter the book's number."); issue.mutateAsync().catch((e) => setError(e.message)); }}>
        <Field label="Lend to a">{(ids) => <Select {...ids} choices={[["student", "Student"], ["employee", "Staff member"]]} value={who} onChange={(event) => { setWho(event.target.value as typeof who); setReader(""); }} />}</Field>
        <Field label="Reader">{(ids) => <Lookup {...ids} table={who === "student" ? "students" : "employees"} value={reader} onChange={(id) => { setReader(id); if (id) input.current?.focus(); }} placeholder="Name or number" />}</Field>
        <Field label="Book number" error={error}>{(ids) => <Input {...ids} ref={input} value={code} onChange={(event) => setCode(event.target.value)} placeholder="L-00042" autoComplete="off" />}</Field>
        <Button type="submit" look="primary" className="sm:mt-6.5" busy={issue.isPending}>Issue book</Button>
      </form>
    </Sheet>
  );
}

function Loans() {
  const [{ state, q }, set] = useFilters({ state: "open", q: "" });
  const { can } = useSession();
  const query = useApi<Row[]>("/library/loans", { state, q }, { keep: true });
  const [returning, setReturning] = useState<Row | null>(null);
  const renew = useAction((id: string) => api.post<Row>(`/library/loans/${id}/renew`), { done: "Loan renewed" });
  const paid = useAction((id: string) => api.post(`/library/loans/${id}/fine-paid`), { done: "Fine marked as paid" });
  const back = useAction((v: Row) => api.post(`/library/loans/${returning?.id}/return`, v), { done: "Book returned", onDone: () => setReturning(null), quiet: true });
  return (
    <>
      <Toolbar><SearchBox className="min-w-48 flex-1 sm:max-w-xs" label="Reader, title or number" value={q} onChange={(value) => set({ q: value })} /><Select aria-label="Which loans" className="!w-auto" choices={[["open", "On loan"], ["overdue", "Overdue"], ["returned", "Returned"]]} value={state} onChange={(event) => set({ state: event.target.value })} /></Toolbar>
      <DataTable label="Loans" rows={query.data} error={query.error} columns={[
        { key: "title", label: "Book", render: (l) => <span className="font-medium">{l.title}<span className="block text-xs font-normal text-soft">{l.accession_no}, {l.author}</span></span> }, { key: "borrower", label: "Reader" },
        { key: "due_on", label: state === "returned" ? "Returned" : "Due", render: (l) => (l.returned_on ? date(l.returned_on) : <span>{date(l.due_on)}{l.is_overdue && <span className="ml-2"><Tag tone="bad">Overdue</Tag></span>}</span>) }, { key: "fine", label: "Fine", num: true, render: (l) => (l.fine_due_paise ? <span>{money(l.fine_due_paise)}{l.returned_on && <span className="block text-xs text-soft">{l.fine_paid ? "Paid" : "Not paid"}</span>}</span> : "–") },
      ]} actions={can("library.circulate") ? (l) => (l.returned_on ? (!l.fine_paid ? <Button small onClick={() => paid.mutate(l.id)}>Fine paid</Button> : null) : <span className="flex items-center gap-1.5"><Button small look="primary" onClick={() => setReturning(l)}>Return</Button><Menu label={`Actions for ${l.title}`} items={[{ label: "Renew", onSelect: () => renew.mutate(l.id) }]} /></span>) : undefined} empty={<Empty title={state === "overdue" ? "Nothing is overdue" : "No loans here"} />} />
      <Modal open={returning !== null} onClose={() => setReturning(null)} title={`Return ${returning?.title ?? ""}`}>{returning && <Form fields={[{ name: "condition", label: "Condition", kind: "choice", required: true, default: "good", choices: [["good", "Good"], ["damaged", "Damaged"], ["lost", "Lost"]] }, { name: "note", label: "Note", max_length: 200 }, ...(returning.fine_due_paise ? [{ name: "fine_paid", label: `Fine of ${money(returning.fine_due_paise)} paid now`, kind: "boolean" as const }] : [])]} submit="Return book" onCancel={() => setReturning(null)} onSubmit={(v) => back.mutateAsync(v)} />}</Modal>
    </>
  );
}

function Catalogue() {
  const [{ q }, set] = useFilters({ q: "" });
  const { can } = useSession();
  const query = useApi<Row[]>("/library/catalogue", { q, limit: 100 }, { keep: true });
  const [copies, setCopies] = useState<Row | null>(null);
  const add = useAction((v: Row) => api.post<Row[]>(`/library/books/${copies?.id}/copies`, v), { done: "Copies added and numbered", onDone: () => setCopies(null), quiet: true });
  return (
    <>
      <Toolbar><SearchBox className="min-w-48 flex-1 sm:max-w-sm" label="Title, author or ISBN" value={q} onChange={(value) => set({ q: value })} /></Toolbar>
      <DataTable label="Catalogue" rows={query.data} error={query.error} columns={[{ key: "title", label: "Book", render: (b) => <span className="font-medium">{b.title}<span className="block text-xs font-normal text-soft">{b.author}</span></span> }, { key: "category", label: "Category" }, { key: "shelf", label: "Shelf" }, { key: "language", label: "Language", minor: true }, { key: "available", label: "Available", num: true, render: (b) => <span className={cx(!b.available && "font-medium text-bad")}>{b.available} of {b.copies}</span> }]} actions={can("library.write") ? (b) => <Menu label={`Actions for ${b.title}`} items={[{ label: "Add copies", onSelect: () => setCopies(b) }]} /> : undefined} empty={<Empty title={q ? "No book matches" : "The catalogue is empty"}>Add books under “Edit books”, or import a list from Excel.</Empty>} />
      <Modal open={copies !== null} onClose={() => setCopies(null)} title={`Add copies of ${copies?.title ?? ""}`}><Form fields={[{ name: "count", label: "How many", kind: "integer", required: true, min: 1, max: 200, default: 1 }, { name: "price_paise", label: "Price of each", kind: "money", help: "Used if a copy is lost." }]} submit="Add copies" onCancel={() => setCopies(null)} onSubmit={(v) => add.mutateAsync(v)} /></Modal>
    </>
  );
}

function Reservations() {
  const query = useApi<Row[]>("/library/reservations");
  return <Load query={query}>{(rows) => <DataTable label="Reservations" rows={rows} columns={[{ key: "title", label: "Book" }, { key: "reader", label: "Reader", render: (r) => <Person name={r.borrower ?? r.reader ?? r.student ?? "–"} /> }, { key: "created_at", label: "Reserved on", render: (r) => date(r.created_at) }, { key: "status", label: "Status", render: (r) => <Tag tone={r.status === "ready" ? "good" : "note"}>{r.status === "ready" ? "Ready to collect" : "Waiting"}</Tag> }]} empty={<Empty title="Nobody is waiting for a book">Families can reserve a book from their own portal when every copy is out.</Empty>} />}</Load>;
}
