import { useState } from "react";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { count, date, money, moneyShort, plural } from "../lib/format";
import { useSession } from "../lib/session";
import { Button, Figures, IconButton, Load, cx } from "../ui/basic";
import { Bars, TimeChart } from "../ui/charts";
import { Modal } from "../ui/feedback";
import { Form, Lookup } from "../ui/form";
import { Minus, Plus } from "../ui/icons";
import { Page, Sheet, Tabbed } from "../ui/page";
import { Register } from "./register";
import { BILL } from "./transport";

export default function Canteen() {
  const { can } = useSession();
  const summary = useApi("/canteen/summary");
  const write = can("canteen.write");
  const [billing, setBilling] = useState(false);
  const bill = useAction((v: Row) => api.post<Row>("/canteen/bill", v), { done: (r) => `${plural(r.issued, "invoice")} issued`, onDone: () => setBilling(false), quiet: true });
  return (
    <Page title="Canteen" actions={can("fees.configure") && write && <Button onClick={() => setBilling(true)}>Bill meal plans</Button>}>
      {write && <Counter />}
      <Tabbed tabs={[
        { key: "sales", label: "Sales", content: () => <Load query={summary}>{(s) => <><Figures items={[{ label: "Sold today", value: money(s.today_paise) }, { label: "This month", value: moneyShort(s.month_paise) }, { label: "On a meal plan", value: count(s.subscribers) }]} /><div className="grid gap-x-8 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]"><TimeChart label="Sales each day" shape="column" data={s.by_day.map((d: Row) => ({ x: d.date, amount: d.amount_paise }))} series={[{ key: "amount", label: "Sold" }]} format={money} axis={moneyShort} /><div><h3 className="px-4 pb-2">Best sellers</h3><Bars label="Best sellers" format={count} rows={s.top_items.map((i: Row) => ({ label: i.item, value: i.quantity }))} /></div></div></>}</Load> },
        { key: "items", label: "Items", content: () => <Register resource="canteen_items" /> }, { key: "menu", label: "Weekly menu", content: () => <Register resource="canteen_menus" addLabel="Add a meal" /> },
        { key: "plans", label: "Meal plans", content: () => <Register resource="meal_plans" /> }, { key: "subs", label: "On a plan", content: () => <Register resource="meal_subscriptions" addLabel="Add a student" /> },
      ]} />
      <Modal open={billing} onClose={() => setBilling(false)} title="Bill meal plans"><Form fields={BILL} submit="Issue invoices" onCancel={() => setBilling(false)} onSubmit={(v) => bill.mutateAsync(v)} /></Modal>
    </Page>
  );
}

function Counter() {
  const items = useApi<Paged>("/canteen/items", { page_size: 100 }).data?.items.filter((i) => i.is_available) ?? [];
  const [student, setStudent] = useState("");
  const [basket, setBasket] = useState<Record<string, number>>({});
  const [topping, setTopping] = useState(false);
  const card = useApi(student ? `/canteen/students/${student}` : null);
  const total = items.reduce((sum, i) => sum + (basket[i.id] ?? 0) * i.price_paise, 0);
  const sell = useAction((paid_by: string) => api.post("/canteen/sales", { student_id: student || null, paid_by, lines: Object.entries(basket).filter(([, n]) => n).map(([item_id, quantity]) => ({ item_id, quantity })) }), { done: `Sold for ${money(total)}`, onDone: () => { setBasket({}); setStudent(""); } });
  const top = useAction((v: Row) => api.post("/canteen/top-up", { ...v, student_id: student }), { done: "Balance topped up", onDone: () => setTopping(false), quiet: true });
  const add = (id: string, n: number) => setBasket({ ...basket, [id]: Math.max(0, (basket[id] ?? 0) + n) });
  return (
    <Sheet title="Counter">
      <div className="grid gap-5 px-4 pb-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <ul className="grid content-start gap-2 sm:grid-cols-2 xl:grid-cols-3">{items.map((i) => { const n = basket[i.id] ?? 0; return <li key={i.id} className={cx("flex items-center gap-1 rounded-md border", n ? "border-brand bg-brand-wash" : "border-line")}><button type="button" onClick={() => add(i.id, 1)} className="min-h-14 min-w-0 flex-1 px-3 text-left" aria-label={`Add ${i.name}`}><span className="block truncate font-medium">{i.name}</span><span className="text-soft">{money(i.price_paise)}</span></button>{n > 0 && <span className="flex items-center gap-1 pr-2"><IconButton small label={`One less ${i.name}`} icon={<Minus size={14} />} onClick={() => add(i.id, -1)} /><span className="w-5 text-center font-semibold tabular-nums">{n}</span></span>}</li>; })}{!items.length && <li className="text-soft">Add canteen items first.</li>}</ul>
        <div className="space-y-3">
          <label className="block"><span className="mb-1 block font-medium">Student</span><Lookup table="students" value={student} onChange={setStudent} placeholder="Leave empty for a cash sale" /></label>
          {card.data && <div className="rounded-md bg-panel px-3.5 py-3"><div className="flex items-center justify-between gap-2"><span>Balance <strong className={cx("text-lg", card.data.balance_paise < total && "text-bad")}>{money(card.data.balance_paise)}</strong></span><Button small icon={<Plus size={13} weight="bold" />} onClick={() => setTopping(true)}>Top up</Button></div>{card.data.dietary_note && <p className="mt-1 font-medium text-bad">{card.data.dietary_note}</p>}</div>}
          <p className="flex items-baseline justify-between"><span>Total</span><span className="text-2xl font-semibold tabular-nums">{money(total)}</span></p>
          <div className="flex gap-2"><Button look="primary" className="flex-1" disabled={!total || !student || (card.data?.balance_paise ?? 0) < total} busy={sell.isPending} onClick={() => sell.mutate("balance")}>From balance</Button><Button className="flex-1" disabled={!total} busy={sell.isPending} onClick={() => sell.mutate("cash")}>Cash</Button></div>
          {card.data?.recent.length > 0 && <details><summary className="text-soft">Recent purchases</summary><ul className="mt-1">{card.data.recent.slice(0, 8).map((r: Row) => <li key={r.id} className="flex justify-between py-0.5 text-soft"><span>{r.item ?? "Top-up"}, {date(r.sold_on)}</span><span className="tabular-nums">{money(r.amount_paise)}</span></li>)}</ul></details>}
        </div>
      </div>
      <Modal open={topping} onClose={() => setTopping(false)} title="Top up the balance"><Form fields={[{ name: "amount_paise", label: "Amount received", kind: "money", required: true }]} submit="Add to balance" onCancel={() => setTopping(false)} onSubmit={(v) => top.mutateAsync(v)} /></Modal>
    </Sheet>
  );
}

