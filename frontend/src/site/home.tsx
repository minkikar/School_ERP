import { useState } from "react";
import { Link } from "react-router";
import type { Row } from "../lib/api";
import { useApi, useTitle } from "../lib/data";
import { money } from "../lib/format";
import { LinkButton, cx } from "../ui/basic";
import { ArrowRight, Bell, Check, X } from "../ui/icons";
import { ERP, LMS, type Module } from "./catalogue";

const CLASS = ["Aarav Menon", "Diya Fernandes", "Farhan Khan", "Kavya Reddy", "Rohan Das", "Tara Singh"];

/** The product's central promise, to try with a finger: a teacher taps, a parent knows. Names are made up. */
function TryIt() {
  const [away, setAway] = useState<string[]>(["Kavya Reddy"]);
  const last = away.at(-1);
  const toggle = (name: string) => setAway(away.includes(name) ? away.filter((n) => n !== name) : [...away, name]);
  return (
    <div className="grid items-start gap-5 text-ink sm:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <section aria-label="Try the register" className="border-t-[5px] border-[#f0b04a] bg-paper">
        <header className="flex items-baseline justify-between px-4 pt-3 pb-2"><h2>Class 6 B</h2><span className="text-soft">Tap who is away</span></header>
        <ul className="divide-y divide-rule">{CLASS.map((name, i) => { const absent = away.includes(name); return <li key={name}><button type="button" aria-pressed={absent} aria-label={`${name}, ${absent ? "absent" : "present"}`} onClick={() => toggle(name)} className={cx("flex w-full items-center gap-3 px-4 py-2 text-left transition-colors", absent ? "bg-bad-wash" : "hover:bg-canvas")}><span className="w-5 text-right text-soft tabular-nums">{i + 1}</span><span className="flex-1 text-base font-medium">{name}</span><span className={cx("inline-flex w-24 items-center justify-center gap-1.5 rounded-md py-1 font-semibold", absent ? "bg-bad text-white" : "bg-good-wash text-good")}>{absent ? <X aria-hidden size={15} weight="bold" /> : <Check aria-hidden size={15} weight="bold" />}{absent ? "Absent" : "Present"}</span></button></li>; })}</ul>
        <p aria-live="polite" className="border-t border-rule px-4 py-2.5 tabular-nums">{CLASS.length - away.length} present, {away.length} absent</p>
      </section>
      <section aria-label="What the parent sees" className="border-t-[5px] border-[#f0b04a] bg-paper sm:mt-12">
        <header className="flex items-center gap-2 px-4 pt-3 pb-1"><Bell aria-hidden size={18} /><h2 className="!text-base">On the parent's phone</h2></header>
        <div aria-live="polite" className="min-h-36 px-4 pb-5">
          {last ? <><p className="mt-1 text-xl font-semibold">{last.split(" ")[0]} was marked absent today</p><p className="mt-1.5 text-soft">Class 6 B. Please tell the school if this is a mistake.</p><p className="mt-3 inline-flex rounded-md bg-brand-wash px-3 py-1.5 font-medium text-brand">Write to the class teacher</p></> : <p className="mt-2 text-soft">Everyone is at school, so nobody gets a message.</p>}
        </div>
      </section>
    </div>
  );
}

const DAY: [string, string, string][] = [
  ["7:05 am", "The bus leaves Charring Cross", "The driver's list shows every stop and rider. The office knows a permit expires next week."],
  ["8:40 am", "Six sections are still unmarked", "The principal sees which ones. Teachers mark theirs from the corridor."],
  ["8:55 am", "A maths teacher is unwell", "Satrika lists who is free in each period and already teaches maths. Three taps and the day is covered."],
  ["10:20 am", "A father pays two instalments", "The accountant ticks both, takes a cheque number and prints one receipt. The ledger, the parent's app and the day's collection change together."],
  ["1:15 pm", "Unit test marks go in", "Enter moves to the next student. A mark above the maximum turns red before it can be saved."],
  ["6:30 pm", "Homework arrives as a photo", "A student hands in from the family phone. The teacher grades it tomorrow, one after another."],
  ["9:00 pm", "A mother checks the week", "Attendance, the next exam and what is due, for both her children, without calling anyone."],
];

const Contents = ({ title, to, rows, from = 1 }: { title: string; to: string; rows: Module[]; from?: number }) => (
  <div>
    <h3 className="mb-2 border-t-[3px] border-ink pt-3 !text-xl">{title}</h3>
    <ol>{rows.map((m, i) => <li key={m.name}><Link to={`${to}#${from + i}`} className="group flex items-baseline py-1.5 text-base no-underline"><span className="font-medium group-hover:underline">{m.name}</span><span aria-hidden className="leader" /><span className="text-soft tabular-nums">{from + i}</span></Link></li>)}</ol>
  </div>
);

export default function SiteHome() {
  useTitle("School ERP and learning for Indian schools");
  const plans = useApi<Row[]>("/public/plans");
  const lowest = plans.data?.length ? Math.min(...plans.data.map((p) => p.monthly_paise)) : null;
  return (
    <>
      <section className="overflow-hidden bg-[#17382e] text-white">
        <div className="mx-auto max-w-[1240px] px-4 pt-8 pb-14 sm:px-8 sm:pt-10 lg:pb-20">
          <p lang="hi" aria-hidden className="shiro text-[clamp(5.5rem,21vw,17.5rem)] text-[#f0b04a]">सत्रिका</p>
          <div className="mt-2 grid items-start gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.12fr)]">
            <div>
              <h1 className="max-w-[13ch] !text-[clamp(2.4rem,5.4vw,4rem)] !leading-[1.04]">The school year, kept in one book.</h1>
              <p className="mt-5 max-w-[46ch] text-lg leading-8 text-[#d5e3dc]">Admissions, attendance, fees, exams and learning for Indian schools of any board. A teacher taps a name, and a parent knows. Try it here.</p>
              <div className="mt-7 flex flex-wrap gap-3"><Link to="/register" className="btn !min-h-12 bg-[#f0b04a] !px-5 !text-base text-[#17211c] hover:bg-[#f6c26b]">Register your school</Link><Link to="/demo" className="btn !min-h-12 border-[#7fa393] !px-5 !text-base text-white hover:bg-white/10">Ask for a demo</Link></div>
              {lowest !== null && <p className="mt-4 text-[#d5e3dc]">Free to try. Then from {money(lowest)} a month for the whole school.</p>}
            </div>
            <TryIt />
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-[1240px] px-4 py-16 sm:px-8 sm:py-24">
        <h2 className="max-w-[20ch] !text-3xl !leading-tight sm:!text-4xl">One Tuesday at school</h2>
        <ol className="mt-8 border-t-[3px] border-ink">{DAY.map(([at, title, text]) => <li key={at} className="grid gap-x-10 gap-y-1 border-b border-line py-5 sm:grid-cols-[130px_minmax(0,1fr)_minmax(0,1.5fr)]"><span className="text-2xl font-semibold text-brand tabular-nums">{at}</span><h3 className="!text-xl">{title}</h3><p className="max-w-[58ch] text-base leading-7 text-soft">{text}</p></li>)}</ol>
      </section>

      <section className="bg-paper">
        <div className="mx-auto max-w-[1240px] px-4 py-16 sm:px-8 sm:py-24">
          <h2 className="!text-3xl !leading-tight sm:!text-4xl">Contents</h2>
          <p className="mt-2 max-w-[56ch] text-lg leading-8 text-soft">Everything shares one set of students, staff and dates, so nothing is typed twice.</p>
          <div className="mt-10 grid gap-x-14 gap-y-10 lg:grid-cols-3"><Contents title="Running the school" to="/erp" rows={ERP.slice(0, 9)} /><Contents title="And also" to="/erp" rows={ERP.slice(9)} from={10} /><Contents title="Teaching and learning" to="/lms" rows={LMS} /></div>
        </div>
      </section>

      <section className="mx-auto grid max-w-[1240px] gap-x-16 gap-y-12 px-4 py-16 sm:px-8 sm:py-24 lg:grid-cols-2">
        <div>
          <h2 className="!text-3xl !leading-tight">Your board's rules, and where they came from</h2>
          <p className="mt-4 max-w-[58ch] text-base leading-7">Marks, grades and pass rules start from a profile for your board. Each profile says how well we could check it: read from the board's own document, taken from other published sources, or a general starting point.</p>
          <p className="mt-3 max-w-[58ch] text-base leading-7">Your school can change every number. We'd rather show you a gap than hide it.</p>
          <p className="mt-5"><LinkButton to="/features#boards">See how boards work <ArrowRight size={16} /></LinkButton></p>
        </div>
        <div>
          <h2 className="!text-3xl !leading-tight">Careful with money and with children</h2>
          <ul className="mt-4 space-y-3 text-base leading-7">{["Each school's records are separated inside the database itself, not only in the screens.", "Refunds, concessions, payroll and marks need a second person. Nobody approves their own.", "The fee ledger and the audit log can be added to, never edited.", "Counselling notes open only for counsellors. Office staff can't see them.", "Parents choose what their child's photo and details may be used for, and can change their mind."].map((text) => <li key={text} className="flex gap-3"><Check aria-hidden size={20} weight="bold" className="mt-1 flex-none text-good" /><span className="max-w-[54ch]">{text}</span></li>)}</ul>
        </div>
      </section>

      <section className="border-t-[6px] border-[#f0b04a] bg-[#17382e] text-white">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center justify-between gap-6 px-4 py-14 sm:px-8"><h2 className="max-w-[22ch] !text-3xl !leading-tight sm:!text-4xl">Open the next session with a clean page.</h2><Link to="/register" className="btn !min-h-12 bg-[#f0b04a] !px-5 !text-base text-[#17211c] hover:bg-[#f6c26b]">Register your school</Link></div>
      </section>
    </>
  );
}
