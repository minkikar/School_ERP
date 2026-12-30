import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useTitle } from "../lib/data";
import { IconButton, cx } from "./basic";
import { ArrowLeft, DotsThree } from "./icons";

type PageProps = { title: string; intro?: ReactNode; back?: { to: string; label: string }; actions?: ReactNode; children: ReactNode; aside?: ReactNode };

export function Page({ title, intro, back, actions, children, aside }: PageProps) {
  useTitle(title);
  return (
    <div className="mx-auto w-full max-w-[1280px] px-4 pt-5 pb-24 sm:px-7 lg:pb-14">
      {back && (
        <Link to={back.to} className="mb-1.5 -ml-1 inline-flex items-center gap-1.5 rounded-sm px-1 py-1 text-xs font-medium text-soft no-underline hover:text-ink">
          <ArrowLeft aria-hidden size={14} weight="bold" /> {back.label}
        </Link>
      )}
      <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1>{title}</h1>
          {intro && <div className="mt-1 max-w-[70ch] text-soft">{intro}</div>}
        </div>
        {actions && <div className="flex flex-wrap gap-2 no-print">{actions}</div>}
      </header>
      {aside ? (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-7">{children}</div>
          <aside className="min-w-0 space-y-7">{aside}</aside>
        </div>
      ) : (
        <div className="space-y-7">{children}</div>
      )}
    </div>
  );
}

/** A sheet of paper hanging from the line. The basic surface for everything inside a page. */
export function Sheet({ title, intro, actions, children, className }: { title?: string; intro?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <section className={cx("hang bg-paper", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 pt-3 pb-2">
          <div className="min-w-0">
            {title && <h2>{title}</h2>}
            {intro && <p className="text-xs text-soft">{intro}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export type TabSpec = { key: string; label: string; count?: number; content: ReactNode | (() => ReactNode); hidden?: boolean };

/** Tabs live in the address bar, so a tab can be linked to and the Back button works. */
export function Tabbed({ tabs, param = "tab", actions }: { tabs: TabSpec[]; param?: string; actions?: ReactNode }) {
  const [search] = useSearchParams();
  const shown = tabs.filter((tab) => !tab.hidden);
  const current = shown.find((tab) => tab.key === search.get(param)) ?? shown[0];
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const active = strip.current?.querySelector('[aria-selected="true"]') as HTMLElement | null;
    if (active && strip.current) strip.current.scrollLeft = active.offsetLeft - strip.current.offsetLeft - 24;
  }, [current?.key]);
  if (!current) return null;
  const link = (key: string) => {
    const next = new URLSearchParams(search);
    if (key === shown[0].key) next.delete(param);
    else next.set(param, key);
    return `?${next}`;
  };
  return (
    <section className="hang bg-paper">
      <div className="flex items-start justify-between gap-4 px-4">
        <div ref={strip} role="tablist" className="-mt-[2px] flex min-w-0 gap-6 overflow-x-auto pt-[2px] [scrollbar-width:none]">
          {shown.map((tab) => (
            <Link key={tab.key} role="tab" replace aria-selected={tab === current} to={link(tab.key)} className="tab" preventScrollReset>
              {tab.label}
              {tab.count !== undefined && tab.count > 0 && <span className="rounded-sm bg-panel px-1.5 text-xs font-medium text-soft tabular-nums">{tab.count}</span>}
            </Link>
          ))}
        </div>
        {actions && <div className="flex flex-none gap-2 py-1.5">{actions}</div>}
      </div>
      <div role="tabpanel" aria-label={current.label} className="border-t border-rule">
        {typeof current.content === "function" ? current.content() : current.content}
      </div>
    </section>
  );
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2 border-b border-rule px-4 py-2.5 no-print">{children}</div>;
}

export type MenuItem = { label: string; onSelect: () => void; danger?: boolean; icon?: ReactNode } | false | null | undefined;

/** Fixed to the viewport, so a scrolling table can't clip it. */
export function Menu({ items, label = "More actions", trigger }: { items: MenuItem[]; label?: string; trigger?: (open: () => void) => ReactNode }) {
  const [at, setAt] = useState<{ top: number; right: number } | null>(null);
  const anchor = useRef<HTMLSpanElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const real = items.filter(Boolean) as Exclude<MenuItem, false | null | undefined>[];
  const open = () => {
    const box = anchor.current?.getBoundingClientRect();
    if (box) setAt({ top: Math.min(box.bottom + 4, window.innerHeight - real.length * 40 - 16), right: Math.max(8, window.innerWidth - box.right) });
  };
  useLayoutEffect(() => {
    if (at) (list.current?.querySelector("button") as HTMLButtonElement | null)?.focus();
  }, [at]);
  useEffect(() => {
    if (!at) return;
    const close = (event: Event) => !list.current?.contains(event.target as Node) && setAt(null);
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") setAt(null);
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      const buttons = [...(list.current?.querySelectorAll("button") ?? [])];
      const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
      buttons[(index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length]?.focus();
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", key);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", key);
      window.removeEventListener("scroll", close, true);
    };
  }, [at]);
  if (!real.length) return null;
  return (
    <span ref={anchor} className="inline-flex" onClick={(event) => event.stopPropagation()}>
      {trigger ? trigger(open) : <IconButton small label={label} aria-haspopup="menu" aria-expanded={Boolean(at)} icon={<DotsThree size={20} weight="bold" />} onClick={open} />}
      {at && (
        <div ref={list} role="menu" className="fixed z-40 min-w-44 rounded-md border border-line bg-paper py-1 shadow-float" style={at}>
          {real.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              className={cx("flex w-full items-center gap-2.5 px-3.5 py-2 text-left hover:bg-canvas focus-visible:bg-canvas", item.danger && "text-bad")}
              onClick={() => {
                setAt(null);
                item.onSelect();
              }}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </div>
      )}
    </span>
  );
}
