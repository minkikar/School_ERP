import { type ReactNode, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useApi, useTitle } from "../lib/data";
import { date, plural } from "../lib/format";
import { Button, Facts, LinkButton, Load, Notice, Status, Tag, TextLink } from "../ui/basic";
import { Form, Input } from "../ui/form";
import { ArrowRight, Check } from "../ui/icons";
import { applicationFields } from "../staff/admissions";
import { EVIDENCE } from "../staff/academics";
import { PlanTable } from "../staff/settings";
import { AuthFrame } from "./frame";
import { ERP, LMS, type Module, PLATFORM } from "./catalogue";
import { SiteHead } from "./layout";

const usePlans = () => useApi<Row[]>("/public/plans").data ?? [];
const Body = ({ children, className = "" }: { children: ReactNode; className?: string }) => <div className={`mx-auto max-w-[1240px] px-4 py-10 sm:px-8 sm:py-14 ${className}`}>{children}</div>;
const START = <><LinkButton look="primary" to="/register">Register your school</LinkButton><LinkButton to="/demo">Ask for a demo</LinkButton></>;

/** Modules set like entries in a book: a number, a heading, and what is inside. */
function ModuleList({ modules }: { modules: Module[] }) {
  const plans = usePlans();
  const from = (feature?: string) => (feature ? plans.find((p) => p.features.includes(feature))?.name : undefined);
  return (
    <ol className="border-t-[3px] border-ink">
      {modules.map((m, i) => (
        <li key={m.name} id={String(i + 1)} className="grid scroll-mt-24 gap-x-10 gap-y-3 border-b border-line py-7 md:grid-cols-[56px_minmax(0,1fr)_minmax(0,1.35fr)]">
          <span className="text-2xl font-semibold text-brand tabular-nums">{i + 1}</span>
          <div><h2 className="!text-2xl !leading-8">{m.name}</h2><p className="mt-1 max-w-[36ch] text-base leading-7 text-soft">{m.line}</p>{from(m.feature) && <p className="mt-2"><Tag>From the {from(m.feature)} plan</Tag></p>}</div>
          <ul className="space-y-2 text-base leading-7">{m.points.map((p) => <li key={p} className="flex gap-3"><Check aria-hidden size={18} weight="bold" className="mt-1.5 flex-none text-good" />{p}</li>)}</ul>
        </li>
      ))}
    </ol>
  );
}

export function Features() {
  const boards = useApi<Row[]>("/public/boards");
  return (
    <>
      <SiteHead title="What Satrika does" action={START}>Two halves that share one set of records: running the school, and teaching in it.</SiteHead>
      <Body className="grid gap-12 lg:grid-cols-2">
        {([["Running the school", "/erp", ERP], ["Teaching and learning", "/lms", LMS]] as [string, string, Module[]][]).map(([title, to, rows]) => <section key={to}><h2 className="mb-1 border-t-[3px] border-ink pt-3 !text-2xl">{title}</h2><ul className="divide-y divide-line">{rows.map((m, i) => <li key={m.name}><Link to={`${to}#${i + 1}`} className="block py-3 no-underline"><span className="text-base font-semibold hover:underline">{m.name}</span><span className="block text-soft">{m.line}</span></Link></li>)}</ul></section>)}
      </Body>
      <section className="bg-paper"><Body><h2 className="mb-6 !text-3xl">Underneath it all</h2><ModuleList modules={PLATFORM} /></Body></section>
      <section id="boards" className="scroll-mt-20"><Body>
        <h2 className="!text-3xl">Boards</h2>
        <p className="mt-3 max-w-[65ch] text-base leading-7">A profile fills in how marks are divided, grades, pass rules and attendance. It saves typing, and that is all it does. Your school is responsible for checking it against the board's current circular. Satrika is not approved by or affiliated with any board.</p>
        <ul className="mt-5 grid gap-3 md:grid-cols-3">{Object.entries(EVIDENCE).map(([key, e]) => <li key={key} className="bg-paper px-4 py-3"><Tag tone={e.tone}>{e.title}</Tag><p className="mt-1.5 text-soft">{e.body}</p></li>)}</ul>
        <Load query={boards}>{(rows) => <ul className="mt-8 columns-1 gap-10 border-t border-line pt-4 sm:columns-2 lg:columns-3">{rows.map((b) => <li key={b.code} className="mb-2 break-inside-avoid"><span className="font-medium">{b.name}</span>{b.evidence && <span className="block text-xs text-soft">{EVIDENCE[b.evidence]?.title}</span>}</li>)}</ul>}</Load>
      </Body></section>
    </>
  );
}

export const Erp = () => <><SiteHead title="Running the school" action={START}>Eighteen modules on one set of students, staff and dates. Switch on what you need.</SiteHead><Body><ModuleList modules={ERP} /></Body></>;
export const Lms = () => <><SiteHead title="Teaching and learning" action={START}>Lessons, homework, tests and marks, for students who may have only a phone to work on.</SiteHead><Body><ModuleList modules={LMS} /></Body></>;

const QUESTIONS: [string, string][] = [
  ["What happens after the trial?", "Pick a plan to go on. If you don't, the school can still read and export its records for a while, but not add to them."],
  ["Can we change plans?", "Yes. Moving up takes effect straight away and you pay the difference for the days left. Moving down starts when the current period ends."],
  ["What if we go over the student limit?", "Everything you have keeps working. You need a larger plan before adding more students."],
  ["Can we take our data with us?", "Yes. Every list exports to Excel or CSV, and a student's whole record can be saved as one file."],
  ["How do we pay?", "Online payment isn't switched on in this installation. Payments here are simulated."],
];

export function Pricing() {
  const plans = useApi<Row[]>("/public/plans");
  const [cycle, setCycle] = useState("monthly");
  return (
    <>
      <SiteHead title="One price for the whole school">Every plan includes admissions, records, attendance, timetable, fees, examinations, communication and the parent and student portals. No charge for each parent or student account.</SiteHead>
      <Body>
        <div role="group" aria-label="Billing" className="mb-5 inline-flex gap-1 rounded-md bg-panel p-1">{["monthly", "annual"].map((c) => <Button key={c} look={cycle === c ? "primary" : "quiet"} aria-pressed={cycle === c} onClick={() => setCycle(c)}>{c === "monthly" ? "Pay each month" : "Pay for a year"}</Button>)}</div>
        <Load query={plans}>{(rows) => <><div className="hang bg-paper"><PlanTable plans={rows} cycle={cycle} action={(p) => <LinkButton small look="primary" to="/register">Try free for {plural(p.trial_days, "day")}</LinkButton>} /></div><p className="mt-3 text-soft">Prices leave out GST. {rows.some((p) => p.annual_paise < p.monthly_paise * 12) && "A year costs less than twelve months."}</p></>}</Load>
        <h2 className="mt-16 mb-2 !text-3xl">Questions schools ask</h2>
        <dl className="border-t-[3px] border-ink">{QUESTIONS.map(([q, a]) => <div key={q} className="grid gap-x-10 gap-y-1 border-b border-line py-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]"><dt className="text-lg font-semibold">{q}</dt><dd className="max-w-[60ch] text-base leading-7 text-soft">{a}</dd></div>)}</dl>
      </Body>
    </>
  );
}

export function About() {
  return (
    <>
      <SiteHead title="A book for the school year">In Sanskrit and Hindi, <span lang="hi">सत्र</span> (satra) is the academic session. Satrika is the small book that goes with it: what a school writes down between one April and the next.</SiteHead>
      <Body className="grid gap-x-16 gap-y-10 lg:grid-cols-2">
        <section className="space-y-4 text-lg leading-8"><h2 className="!text-2xl">Why it exists</h2><p>Many schools keep the same child's name in six places: the register, the fee book, the marks sheet, the bus list, a messaging group and someone's laptop. When one changes, the others don't.</p><p>Satrika keeps one record and gives each person the part they need. The teacher gets a register. The accountant gets a counter. The parent gets an answer.</p></section>
        <section className="space-y-4 text-lg leading-8"><h2 className="!text-2xl">How we decide things</h2><p>If a teacher uses it every morning, it has to work with one thumb. If money or marks can change, two people have to agree. If we couldn't check a rule, the screen says so.</p><p>This installation runs on a single computer for development. Messages, payments and bus positions are simulated, and marked that way wherever they appear.</p></section>
      </Body>
      <Body className="!pt-0"><LinkButton to="/contact">Talk to us <ArrowRight size={16} /></LinkButton></Body>
    </>
  );
}

function LeadForm({ kind }: { kind: "contact" | "demo" }) {
  const [sent, setSent] = useState(false);
  if (sent) return <div className="px-5 pb-5"><Notice tone="good" title="Thank you, we have your message">We'll reply to the email address you gave.</Notice></div>;
  return (
    <Form
      fields={[{ name: "name", label: "Your name", required: true, half: true, autoComplete: "name" }, { name: "email", label: "Email", kind: "email", required: true, autoComplete: "email" }, { name: "phone", label: "Phone", kind: "phone", autoComplete: "tel" }, { name: "school", label: "School", required: kind === "demo", half: true, autoComplete: "organization" }, ...(kind === "demo" ? [{ name: "students", label: "Students", kind: "choice" as const, choices: ["Under 300", "300 to 600", "600 to 1,200", "Over 1,200"].map((x): [string, string] => [x, x]) }] : []), { name: "message", label: kind === "demo" ? "What would you like to see?" : "Your message", kind: "long_text", required: kind === "contact", max_length: 2000 }]}
      submit={kind === "demo" ? "Ask for a demo" : "Send"}
      onSubmit={async (v) => { await api.post("/public/leads", { ...v, kind }); setSent(true); }}
    ><p className="text-xs text-soft">We use these details only to reply to you. See the <TextLink to="/privacy">privacy notice</TextLink>.</p></Form>
  );
}

const FormPage = ({ kind, title, children }: { kind: "contact" | "demo"; title: string; children: ReactNode }) => <><SiteHead title={title}>{children}</SiteHead><Body><section className="hang max-w-2xl bg-paper pt-5"><LeadForm kind={kind} /></section></Body></>;
export const Contact = () => <FormPage kind="contact" title="Write to us">Questions, problems or ideas. If your school already uses Satrika, “Help and support” inside the app reaches us faster.</FormPage>;
export const Demo = () => <FormPage kind="demo" title="See it with your own questions">Tell us a little about your school and what you'd like to look at. Or <TextLink to="/register">register</TextLink> and look around by yourself.</FormPage>;

// Legal pages. Drafts for a development build, and they say so. --------------------------------------------------------------

const Draft = () => <Notice tone="warn" title="Draft for a development build">A qualified lawyer has not reviewed this text. It must be reviewed before Satrika is offered to any real school.</Notice>;
const Legal = ({ title, children }: { title: string; children: ReactNode }) => <><SiteHead title={title} /><Body><Draft /><article className="prose-plain mt-8 text-base leading-7">{children}</article></Body></>;

export const Terms = () => (
  <Legal title="Terms of use">
    <h2>1. Who these terms are between</h2><p>These terms apply between Satrika and the school that registers. The person who registers confirms that they may act for the school.</p>
    <h2>2. What you get</h2><p>The school may use the parts of Satrika in its plan, for its own students, families and staff, during the trial and each paid period.</p>
    <h2>3. The school's records</h2><p>Records entered by the school belong to the school. Satrika uses them only to provide the service and to keep it safe. The school can export its records at any time while its account is open, and for a limited period afterwards.</p>
    <h2>4. What the school takes care of</h2><ul><li>Having a lawful reason for the personal data it enters, and consent where consent is needed.</li><li>Giving accounts only to people who should have them, and removing access when they leave.</li><li>Checking board rules, fee rules, payroll rules and printed documents before relying on them.</li></ul>
    <h2>5. Fair use</h2><p>Don't try to reach another school's records, disrupt the service, upload harmful files or use Satrika to send unwanted messages.</p>
    <h2>6. Prices and payment</h2><p>Prices are those shown when a period begins, without GST. If a payment is late, there is a period of grace, then the account becomes read-only, then it is suspended. Records are not deleted because of a late payment without written notice.</p>
    <h2>7. Boards and government bodies</h2><p>Satrika is independent. No school board, ministry or department has approved, endorsed or checked it.</p>
    <h2>8. Ending the agreement</h2><p>The school can cancel at any time. The plan runs to the end of the paid period.</p>
    <h2>9. Responsibility</h2><p>The limits of each side's responsibility, the governing law and how disputes are settled have to be completed by a lawyer before this service is offered.</p>
  </Legal>
);

export const PrivacyNotice = () => (
  <Legal title="Privacy notice">
    <h2>Two different roles</h2><p>For the records of students, families and staff, the school decides what is collected and why. Satrika handles those records on the school's behalf. If you are a parent, a student or a member of staff, your school is the first place to ask.</p><p>For the accounts of people who register a school or write to us, Satrika decides, and this notice applies directly.</p>
    <h2>What is kept</h2><ul><li>Account details: name, email or sign-in ID, a scrambled password, and when you last signed in.</li><li>School records: what the school enters, such as attendance, fees, marks and messages.</li><li>Safety records: who changed what, and when, with the network address used.</li></ul><p>There is no advertising and no tracking by other companies. One cookie keeps you signed in. Nothing else is stored to follow you.</p>
    <h2>Children</h2><p>Most people in a school's records are children. Accounts for students are created by the school, not by the child. Satrika doesn't profile children for advertising or show them any. Parents can see and change consent for photographs, bus tracking, APAAR and outside messages in their own portal.</p>
    <h2>Who can see records</h2><p>People at the school see what their role allows. Counselling notes are limited to counsellors. Satrika's own staff can see billing, usage and support messages, not student records.</p>
    <h2>Your requests</h2><p>Parents can ask to see, correct or erase data, or to withdraw a consent, from “Privacy” in their portal. The school answers. Some records, such as fee ledgers and marks, may have to be kept for legal or audit reasons.</p>
    <h2>How long records are kept</h2><p>The school decides how long to keep its records. When a school closes its account, its records can be exported and are then removed after a period that must be stated here before launch.</p>
    <h2>If something goes wrong</h2><p>If personal data is lost or seen by the wrong person, we tell the affected schools and the authorities the law names, without delay.</p>
    <h2>Contact</h2><p>The name and address of the person responsible for privacy must be added here before launch.</p>
  </Legal>
);

// Public tools -----------------------------------------------------------------------------------------------------------------

/** Each school's own admission form, in the school's colour. */
export function Apply() {
  const { slug = "" } = useParams();
  const query = useApi(`/public/admissions/${slug}`);
  const [sent, setSent] = useState<Row | null>(null);
  const [find, setFind] = useState({ number: "", code: "" });
  const [found, setFound] = useState<Row | null>(null);
  const [problem, setProblem] = useState("");
  if (query.error) return <AuthFrame title="This form isn't available" intro="The school may not be taking applications online. Please contact the school office."><div className="pb-5" /></AuthFrame>;
  if (!query.data) return <AuthFrame title="Admission form"><Load query={query}>{() => null}</Load></AuthFrame>;
  const s = query.data;
  if (sent) return <AuthFrame title="Application received" intro={`${s.school} will be in touch.`}><div className="space-y-4 px-5 pb-6"><Facts items={[["Application number", <strong key="n" className="text-lg">{sent.number}</strong>], ["Tracking code", <strong key="c" className="text-lg">{sent.tracking_code}</strong>]]} /><p className="text-soft">Keep both. You need them to check the progress on this page.</p></div></AuthFrame>;
  return (
    <AuthFrame wide title={`Apply to ${s.school}`} intro={`${s.city}. Admission for ${s.year}.`}>
      <Form fields={applicationFields(s.classes.map((c: Row) => [c.id, c.name]))} submit="Send application" onSubmit={async (v) => { setSent(await api.post<Row>(`/public/admissions/${slug}`, v)); window.scrollTo(0, 0); }}><p className="text-xs text-soft">The school uses these details to consider the application and to contact you about it.</p></Form>
      <section className="border-t border-line px-5 py-5"><h2 className="mb-2 !text-base">Already applied?</h2><form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); setProblem(""); api.get<Row>(`/public/admissions/${slug}/track`, find).then(setFound, (e) => { setFound(null); setProblem(e.message); }); }}><label className="flex-1"><span className="mb-1 block text-xs">Application number</span><Input value={find.number} onChange={(event) => setFind({ ...find, number: event.target.value })} /></label><label className="flex-1"><span className="mb-1 block text-xs">Tracking code</span><Input value={find.code} onChange={(event) => setFind({ ...find, code: event.target.value })} /></label><Button type="submit" disabled={!find.number || !find.code}>Check</Button></form>{problem && <p role="alert" className="mt-2 font-medium text-bad">{problem}</p>}{found && <p className="mt-3 flex items-center gap-2">{found.child_name}: <Status value={found.status} /></p>}</section>
    </AuthFrame>
  );
}

export function Verify() {
  const { code } = useParams();
  const [search, setSearch] = useSearchParams();
  const asked = code ?? search.get("code") ?? "";
  const [text, setText] = useState("");
  const query = useApi(asked ? `/public/verify/${encodeURIComponent(asked)}` : null);
  return (
    <AuthFrame title="Check a certificate" intro="Scan the QR code on the certificate, or type the code printed under it.">
      {asked && (query.error ? <div className="px-5 pb-5"><Notice tone="bad" title="We can't find this certificate">Check the code. If it is right, this certificate wasn't issued through Satrika.</Notice></div> : <Load query={query}>{(c) => <div className="space-y-2 px-5 pb-5"><Notice tone={c.status === "issued" ? "good" : "bad"} title={c.status === "issued" ? "This certificate is genuine" : "This certificate has been revoked"} /><Facts items={[["Certificate", c.title], ["Number", c.number], ["Name", c.name], ["Issued on", date(c.issued_on)], ["Issued by", c.school]]} /></div>}</Load>)}
      <form className="flex gap-2 px-5 pb-6" onSubmit={(event) => { event.preventDefault(); setSearch({ code: text.trim() }); }}><Input aria-label="Certificate code" placeholder="Certificate code" value={text} onChange={(event) => setText(event.target.value)} /><Button type="submit" look="primary" disabled={!text.trim()}>Check</Button></form>
    </AuthFrame>
  );
}

export function NotFound() {
  useTitle("Page not found");
  return <div className="mx-auto max-w-[1240px] px-4 py-20 sm:px-8"><div className="border-t-[6px] border-ink pt-6"><h1 className="!text-4xl">This page isn't in the book</h1><p className="mt-3 max-w-[50ch] text-lg text-soft">The address may be mistyped, or the page may have moved.</p><p className="mt-6"><LinkButton look="primary" to="/">Go to the start</LinkButton></p></div></div>;
}

