import { useState } from "react";
import { type Paged, type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { count, date, money, moneyShort, toPaise } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Button, Empty, Figures, IconButton, Load, Status, cx } from "../ui/basic";
import { Drawer, useConfirm } from "../ui/feedback";
import { Form, Input, Select } from "../ui/form";
import { Plus, X } from "../ui/icons";
import { Page, Sheet, Tabbed, Toolbar } from "../ui/page";
import { Register } from "./register";

export default function Inventory() {
  const { can } = useSession();
  const { user } = useMe();
  const write = can("inventory.write");
  const summary = useApi("/inventory/summary");
  const [moving, setMoving] = useState(false);
  const move = useAction((v: Row) => api.post("/inventory/movements", v), { done: "Stock updated", onDone: () => setMoving(false), quiet: true });
  const decide = useAction(({ id, approve }: Row) => api.post(`/inventory/requests/${id}/decide`, { approve }), { done: (_, v) => (v.approve ? "Request approved" : "Request declined") });
  const s = summary.data;
  return (
    <Page title="Stock and assets" actions={write && <Button look="primary" onClick={() => setMoving(true)}>Issue or receive stock</Button>} aside={s && <>
      <Sheet title="Running low">{s.low_stock.length ? <ul className="divide-y divide-rule">{s.low_stock.map((i: Row) => <li key={i.id} className="flex justify-between gap-3 px-4 py-2.5"><span>{i.name}</span><span className={cx("tabular-nums font-semibold", i.on_hand <= 0 && "text-bad")}>{count(i.on_hand)} {i.unit}</span></li>)}</ul> : <p className="px-4 pb-4 text-soft">Everything is above its reorder level.</p>}</Sheet>
      <Sheet title="Assets"><Figures items={[{ label: "Value at cost", value: moneyShort(s.asset_value_paise) }, { label: "In use", value: count(s.assets.in_use ?? 0) }, { label: "Under repair", value: count(s.assets.under_repair ?? 0) }]} /></Sheet>
    </>}>
      <Tabbed tabs={[
        { key: "items", label: "Items", content: () => <Register resource="items" columns={["name", "code", "category_id", "on_hand", "unit", "reorder_level"]} show={{ on_hand: (i) => <span className={cx("font-semibold", i.on_hand <= i.reorder_level && "text-bad")}>{count(i.on_hand)}</span> }} /> },
        { key: "requests", label: "Requests", count: s?.requests_pending, content: () => <Register resource="purchase_requests" addLabel="Ask for something" rowActions={(r) => (can("inventory.approve") && r.status === "pending" && r.requested_by !== user.id ? [{ label: "Approve", onSelect: () => decide.mutate({ id: r.id, approve: true }) }, { label: "Decline", danger: true, onSelect: () => decide.mutate({ id: r.id, approve: false }) }] : [])} /> },
        { key: "orders", label: "Orders", count: s?.orders_open, content: () => <Orders canWrite={write} /> },
        { key: "history", label: "Movements", content: () => <Register resource="stock_movements" /> },
        { key: "assets", label: "Assets", content: () => <Register resource="assets" /> },
        { key: "services", label: "Repairs and services", content: () => <Register resource="asset_services" addLabel="Record a service" /> },
        { key: "suppliers", label: "Suppliers", content: () => <Register resource="suppliers" /> },
        { key: "categories", label: "Categories", hidden: !write, content: () => <Register resource="item_categories" /> },
      ]} />
      <Drawer open={moving} onClose={() => setMoving(false)} title="Issue or receive stock"><Form fields={[{ name: "kind", label: "What happened", kind: "choice", required: true, default: "issued", choices: [["issued", "Given out"], ["received", "Received"], ["returned", "Came back"], ["damaged", "Damaged or lost"], ["adjusted", "Counted, and corrected"]] }, { name: "item_id", label: "Item", kind: "reference", reference: "items", required: true }, { name: "quantity", label: "Quantity", kind: "decimal", required: true, help: "For a correction, enter the difference. Use a minus sign to take away." }, { name: "issued_to", label: "Given to", half: true, when: (v) => v.kind === "issued" || v.kind === "returned" }, { name: "note", label: "Note", max_length: 200 }]} submit="Save" onCancel={() => setMoving(false)} onSubmit={(v) => move.mutateAsync(v)} /></Drawer>
    </Page>
  );
}

function Orders({ canWrite }: { canWrite: boolean }) {
  const query = useApi<Row[]>("/inventory/orders");
  const [writing, setWriting] = useState(false);
  const [receiving, setReceiving] = useState<Row | null>(null);
  const confirm = useConfirm();
  const receive = useAction((lines: Record<string, string>) => api.post(`/inventory/orders/${receiving?.id}/receive`, { lines }), { done: "Stock received", onDone: () => setReceiving(null), quiet: true });
  const cancel = useAction((id: string) => api.post(`/inventory/orders/${id}/cancel`), { done: "Order cancelled" });
  return (
    <>
      {canWrite && <Toolbar><span className="ml-auto"><Button look="primary" icon={<Plus size={16} weight="bold" />} onClick={() => setWriting(true)}>New order</Button></span></Toolbar>}
      <Load query={query}>{(rows) => !rows.length ? <Empty title="No purchase orders yet">When goods arrive, receive them against the order and stock goes up by itself.</Empty> : (
        <ul className="divide-y divide-rule">{rows.map((o) => (
          <li key={o.id} className="px-4 py-3.5">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2"><span className="font-semibold">{o.number}</span><span className="min-w-0 flex-1">{o.labels?.supplier_id}</span><span className="tabular-nums">{money(o.total_paise)}</span><Status value={o.status} />{canWrite && ["ordered", "partially_received"].includes(o.status) && <Button small look="primary" onClick={() => setReceiving(o)}>Receive</Button>}{canWrite && o.status === "ordered" && <Button small look="quiet" onClick={async () => (await confirm({ title: `Cancel ${o.number}?`, action: "Cancel order", danger: true })) && cancel.mutate(o.id)}>Cancel</Button>}</div>
            <p className="mt-1 text-soft">Ordered {date(o.ordered_on)}. {o.lines.map((l: Row) => `${l.item} ${count(l.received)}/${count(l.quantity)} ${l.unit}`).join(", ")}</p>
          </li>
        ))}</ul>
      )}</Load>
      <Drawer open={writing} onClose={() => setWriting(false)} title="New purchase order"><OrderEditor onDone={() => setWriting(false)} /></Drawer>
      <Drawer open={receiving !== null} onClose={() => setReceiving(null)} title={`Receive ${receiving?.number ?? ""}`}>{receiving && <Form fields={receiving.lines.filter((l: Row) => l.received < l.quantity).map((l: Row) => ({ name: l.id, label: `${l.item} (${count(l.quantity - l.received)} ${l.unit} to come)`, kind: "decimal", min: 0, max: l.quantity - l.received, default: String(l.quantity - l.received) }))} submit="Add to stock" onCancel={() => setReceiving(null)} onSubmit={(v) => receive.mutateAsync(Object.fromEntries(Object.entries(v).filter(([, n]) => Number(n) > 0)))} />}</Drawer>
    </>
  );
}

function OrderEditor({ onDone }: { onDone: () => void }) {
  const items = useApi<Paged>("/inventory/items", { page_size: 200 }).data?.items ?? [];
  const suppliers = useApi<Paged>("/inventory/suppliers", { page_size: 100 }).data?.items ?? [];
  const [supplier, setSupplier] = useState("");
  const [on, setOn] = useState("");
  const [rows, setRows] = useState([{ item_id: "", quantity: "", price: "" }]);
  const set = (i: number, change: Partial<(typeof rows)[0]>) => setRows(rows.map((r, n) => (n === i ? { ...r, ...change } : r)));
  const save = useAction(() => api.post("/inventory/orders", { supplier_id: supplier, expected_on: on || null, note: "", lines: rows.map((r) => ({ item_id: r.item_id, quantity: r.quantity, unit_paise: toPaise(r.price) })) }), { done: "Order created", onDone });
  const bad = !supplier || rows.some((r) => !r.item_id || !(Number(r.quantity) > 0) || toPaise(r.price) === null);
  return (
    <div className="space-y-4 px-5 pb-6">
      <label className="block"><span className="mb-1 block font-medium">Supplier</span><Select empty="Choose…" choices={suppliers.map((s) => [s.id, s.name])} value={supplier} onChange={(event) => setSupplier(event.target.value)} /></label>
      <label className="block"><span className="mb-1 block font-medium">Expected on</span><Input type="date" className="!w-auto" value={on} onChange={(event) => setOn(event.target.value)} /></label>
      <ul className="space-y-2">{rows.map((r, i) => <li key={i} className="flex gap-2"><Select aria-label="Item" empty="Item" choices={items.map((x) => [x.id, x.name])} value={r.item_id} onChange={(event) => set(i, { item_id: event.target.value })} /><Input aria-label="Quantity" inputMode="decimal" placeholder="Qty" className="!w-20 text-right" value={r.quantity} onChange={(event) => set(i, { quantity: event.target.value })} /><Input aria-label="Price of each" inputMode="decimal" placeholder="₹ each" className="!w-24 text-right" value={r.price} onChange={(event) => set(i, { price: event.target.value })} /><IconButton label="Remove" icon={<X size={15} />} onClick={() => setRows(rows.filter((_, n) => n !== i))} /></li>)}</ul>
      <Button small look="quiet" icon={<Plus size={13} weight="bold" />} onClick={() => setRows([...rows, { item_id: "", quantity: "", price: "" }])}>Add an item</Button>
      <div className="flex items-center justify-end gap-2"><span className="mr-auto font-semibold">{money(rows.reduce((sum, r) => sum + Math.round((Number(r.quantity) || 0) * (toPaise(r.price) ?? 0)), 0))}</span><Button onClick={onDone}>Cancel</Button><Button look="primary" disabled={bad} busy={save.isPending} onClick={() => save.mutate()}>Create order</Button></div>
    </div>
  );
}
