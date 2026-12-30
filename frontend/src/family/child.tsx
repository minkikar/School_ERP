import { type ReactNode, createContext, useContext, useEffect, useMemo, useState } from "react";
import { type Child, useMe } from "../lib/session";
import { Avatar, Empty, cx } from "../ui/basic";
import { Page, Sheet } from "../ui/page";

type Value = { child: Child | null; children: Child[]; choose: (id: string) => void };
const Context = createContext<Value>({ child: null, children: [], choose: () => undefined });

const KEY = "satrika-child";

/** Which child a parent is looking at. A student is always looking at themselves. */
export function ChildProvider({ children: content }: { children: ReactNode }) {
  const me = useMe();
  const [id, setId] = useState(() => localStorage.getItem(KEY) ?? "");
  const all = useMemo<Child[]>(() => (me.portal === "student" && me.student_id ? [{ id: me.student_id, name: me.user.name, admission_no: "", section: null, section_id: null, roll_no: null, photo_file_id: null, status: "active" }] : (me.children ?? [])), [me]);
  const child = all.find((c) => c.id === id) ?? all[0] ?? null;
  useEffect(() => { if (child && me.portal === "parent") localStorage.setItem(KEY, child.id); }, [child, me.portal]);
  return <Context value={{ child, children: all, choose: setId }}>{content}</Context>;
}

export const useChildren = () => useContext(Context);

/** For pages that only make sense with a child. The provider's layout shows a message when there is none. */
export function useChild(): Child {
  const { child } = useContext(Context);
  if (!child) throw new Error("No child on this account");
  return child;
}

/** Children hang from the line like tabs. Hidden when there is only one. */
export function ChildSwitch() {
  const { child, children, choose } = useChildren();
  if (children.length < 2) return null;
  return (
    <div className="border-b border-line bg-paper">
      <div role="tablist" aria-label="Your children" className="mx-auto flex max-w-[1280px] gap-1 overflow-x-auto px-3 sm:px-6">
        {children.map((c) => (
          <button key={c.id} type="button" role="tab" aria-selected={c.id === child?.id} onClick={() => choose(c.id)} className={cx("flex flex-none items-center gap-2.5 border-b-[4px] px-3 py-2 text-left", c.id === child?.id ? "border-brand" : "border-transparent text-soft hover:text-ink")}>
            <Avatar name={c.name} fileId={c.photo_file_id} size={30} />
            <span className="leading-tight"><span className="block font-semibold">{c.name.split(" ")[0]}</span><span className="block text-xs text-soft">{c.section}</span></span>
          </button>
        ))}
      </div>
    </div>
  );
}

export const NoChildren = () => <Page title="Welcome"><Sheet><Empty title="No child is linked to this account yet">Ask the school office to add you as a parent or guardian. They need the phone number or email you gave at admission.</Empty></Sheet></Page>;
