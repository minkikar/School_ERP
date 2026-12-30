import { type ReactNode, Suspense, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi, useDebounced } from "../lib/data";
import { ago, date } from "../lib/format";
import { useMe, useSession } from "../lib/session";
import { Avatar, IconButton, Loading, Notice, TextLink, cx, useStoredUrl } from "../ui/basic";
import { Drawer, Modal } from "../ui/feedback";
import { Bell, CaretDown, Check, List, MagnifyingGlass, SignOut, UserCircle } from "../ui/icons";
import { Menu, type MenuItem } from "../ui/page";
import { Wordmark } from "./brand";
import type { NavGroup, NavItem } from "./nav";

function SchoolBadge() {
  const { school, memberships, membership_id } = useMe();
  const { reload } = useSession();
  const navigate = useNavigate();
  const { data: logo } = useStoredUrl(school?.logo_file_id);
  const change = useAction((id: string) => api.post(`/auth/switch/${id}`), { onDone: () => { void reload().then(() => navigate("/home")); } });
  if (!school) return <Wordmark />;
  const face = (
    <span className="flex min-w-0 items-center gap-2.5">
      {logo ? <img src={logo} alt="" className="size-9 flex-none rounded-md bg-white object-contain" /> : <span aria-hidden className="flex size-9 flex-none items-center justify-center rounded-md bg-brand text-base font-semibold text-(--on-school,#fff)">{school.name[0]}</span>}
      <span className="min-w-0 text-left leading-tight">
        <span className="line-clamp-2 font-semibold">{school.name}</span>
      </span>
    </span>
  );
  if (memberships.length < 2) return face;
  const items: MenuItem[] = memberships.map((m) => ({ label: `${m.school}, ${m.roles[0] ?? ""}`, icon: m.id === membership_id ? <Check size={16} weight="bold" /> : <span className="w-4" />, onSelect: () => m.id !== membership_id && change.mutate(m.id) }));
  return <Menu label="Switch school" items={items} trigger={(open) => <button type="button" onClick={open} aria-label="Switch school" className="flex w-full items-center justify-between gap-2 rounded-md p-1 -m-1 hover:bg-line/60">{face}<CaretDown size={14} className="flex-none" /></button>} />;
}

function NavList({ groups, onNavigate }: { groups: NavGroup[]; onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="space-y-4">
      {groups.map((group) => (
        <div key={group.title || "main"}>
          {group.title && <p className="mb-1 px-2.5 text-xs font-medium text-faint">{group.title}</p>}
          <ul className="space-y-px">
            {group.items.map(({ key, label, to, icon: Icon }) => (
              <li key={key}>
                <NavLink to={to} end={["/app", "/app/exams", "/app/fees", "/family", "/learn", "/console"].includes(to)} className="nav-link" onClick={onNavigate}>
                  <Icon aria-hidden size={19} className="flex-none" /> {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function Notifications() {
  const { unread = 0 } = useMe();
  const { reload } = useSession();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const list = useApi(open ? "/notifications" : null, { page_size: 30 });
  const read = useAction((id?: string) => api.post("/notifications/read", {}, { notification_id: id }), { refresh: ["/notifications"], onDone: () => void reload() });
  return (
    <>
      <span className="relative">
        <IconButton label={unread ? `Notifications, ${unread} unread` : "Notifications"} icon={<Bell size={20} />} onClick={() => setOpen(true)} />
        {unread > 0 && <span aria-hidden className="pointer-events-none absolute -top-0.5 -right-0.5 min-w-4.5 rounded-full bg-bad px-1 text-center text-[11px] leading-4.5 font-semibold text-white">{unread > 99 ? "99+" : unread}</span>}
      </span>
      <Drawer open={open} onClose={() => setOpen(false)} title="Notifications">
        {!list.data ? <Loading /> : (
          <>
            {unread > 0 && <div className="border-b border-rule px-5 pb-2 text-right"><button type="button" className="text-xs font-medium text-brand hover:underline" onClick={() => read.mutate(undefined)}>Mark all as read</button></div>}
            <ul className="divide-y divide-rule">
              {list.data.items.map((n: Row) => (
                <li key={n.id}>
                  <button type="button" className="block w-full px-5 py-3 text-left hover:bg-canvas" onClick={() => { if (!n.read_at) read.mutate(n.id); if (n.link) { setOpen(false); navigate(n.link); } }}>
                    <span className="flex items-start justify-between gap-3">
                      <span className={cx(!n.read_at && "font-semibold")}>{n.title}</span>
                      <span className="flex-none text-xs text-soft">{ago(n.created_at)}</span>
                    </span>
                    {n.body && <span className="mt-0.5 line-clamp-2 block text-soft">{n.body}</span>}
                  </button>
                </li>
              ))}
              {!list.data.items.length && <li className="px-5 py-10 text-center text-soft">You're up to date.</li>}
            </ul>
          </>
        )}
      </Drawer>
    </>
  );
}

/** Finds pages and records from the keyboard. */
function Search({ items }: { items: NavItem[] }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const query = useDebounced(text.trim(), 200);
  const navigate = useNavigate();
  const { data: found, isFetching } = useApi<Row[]>(open && query.length >= 2 ? "/search" : null, { q: query }, { keep: true });
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const pages = items.filter((i) => text && i.label.toLowerCase().includes(text.toLowerCase())).slice(0, 5).map((i) => ({ kind: "Page", title: i.label, detail: "", link: i.to, id: i.to }));
  const results = [...pages, ...(query.length >= 2 ? (found ?? []) : [])] as Row[];
  const go = (link: string) => {
    setOpen(false);
    setText("");
    navigate(link);
  };
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="flex min-h-9.5 min-w-0 flex-1 items-center gap-2 rounded-md border border-line bg-paper px-3 text-left text-faint hover:border-[#96a49c] sm:max-w-md">
        <MagnifyingGlass aria-hidden size={17} /> <span className="truncate">Search</span>
        <kbd className="ml-auto hidden rounded-sm bg-panel px-1.5 font-sans text-xs text-soft sm:inline">Ctrl K</kbd>
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title="Search">
        <div className="px-5 pb-4">
          <input
            autoFocus className="control" placeholder="A student, a phone number, a page…" aria-label="Search" value={text}
            onChange={(event) => { setText(event.target.value); setActive(0); }}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") setActive((n) => Math.min(n + 1, results.length - 1));
              else if (event.key === "ArrowUp") setActive((n) => Math.max(0, n - 1));
              else if (event.key === "Enter" && results[active]) go(results[active].link);
              else return;
              event.preventDefault();
            }}
          />
          <ul className="mt-2 max-h-80 overflow-y-auto">
            {results.map((r, i) => (
              <li key={`${r.kind}-${r.id}`}>
                <button type="button" onMouseEnter={() => setActive(i)} onClick={() => go(r.link)} className={cx("flex w-full items-baseline justify-between gap-3 rounded-md px-3 py-2 text-left", i === active && "bg-brand-wash")}>
                  <span className="min-w-0"><span className="font-medium">{r.title}</span> {r.detail && <span className="text-soft">{r.detail}</span>}</span>
                  <span className="flex-none text-xs text-soft">{r.kind}</span>
                </button>
              </li>
            ))}
            {query.length >= 2 && !results.length && <li className="px-3 py-4 text-soft">{isFetching ? "Searching…" : `Nothing matches “${query}”.`}</li>}
          </ul>
        </div>
      </Modal>
    </>
  );
}

function UserMenu() {
  const { user, roles } = useMe();
  const { signOut } = useSession();
  const navigate = useNavigate();
  return (
    <Menu
      label="Your account"
      items={[{ label: "Account and security", icon: <UserCircle size={18} />, onSelect: () => navigate("/account") }, { label: "Sign out", icon: <SignOut size={18} />, onSelect: () => void signOut() }]}
      trigger={(open) => (
        <button type="button" onClick={open} aria-label="Your account" className="flex items-center gap-2 rounded-md p-1 hover:bg-panel">
          <Avatar name={user.name} size={32} />
          <span className="hidden text-left leading-tight xl:block"><span className="block font-medium">{user.name}</span><span className="block text-xs text-soft">{roles[0] ?? user.platform_role}</span></span>
        </button>
      )}
    />
  );
}

function Banners() {
  const { subscription, portal } = useMe();
  const { data: notices } = useApi<Row[]>("/platform-notices");
  const late = subscription?.status === "past_due" && portal === "admin";
  const trial = subscription?.status === "trialing" && portal === "admin" ? Math.ceil((new Date(subscription.period_end).getTime() - Date.now()) / 86_400_000) : null;
  return (
    <>
      {notices?.map((n) => <Notice key={n.id} tone={n.level === "important" ? "warn" : "note"} title={n.title}>{n.body}</Notice>)}
      {late && <Notice tone="warn" title="Your Satrika payment is overdue" action={<TextLink to="/app/settings/plan">See the invoice</TextLink>} />}
      {trial !== null && trial <= 7 && <Notice title={`Your free trial ends on ${date(subscription?.period_end)}`} action={<TextLink to="/app/settings/plan">Choose a plan</TextLink>} />}
    </>
  );
}

type ShellProps = {
  groups: NavGroup[];
  bottom: NavItem[];
  search?: boolean;
  /** Fixed under the top bar, such as the choice of child. */
  under?: ReactNode;
  /** Shown in place of every page, for an account that has nothing to open yet. */
  blocked?: ReactNode;
};

export function Shell({ groups, bottom, search = true, under, blocked }: ShellProps) {
  const [menu, setMenu] = useState(false);
  const { pathname } = useLocation();
  const { school, year } = useMe();
  useEffect(() => void window.scrollTo(0, 0), [pathname]);
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[256px_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-ink focus:px-3 focus:py-2 focus:text-white">Skip to content</a>
      <aside className="sticky top-0 hidden h-dvh flex-col bg-panel lg:flex no-print">
        <div className="px-4 pt-4 pb-3"><SchoolBadge /></div>
        <div className="min-h-0 flex-1 overflow-y-auto px-2.5 pb-4"><NavList groups={groups} /></div>
        {school && <Link to="/home" aria-label="Satrika" className="flex items-center gap-2 border-t border-line px-4 py-3 text-xs text-soft no-underline"><Wordmark size={18} /> {year && <span className="ml-auto">{year.name}</span>}</Link>}
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-30 flex items-center gap-2 border-b border-line bg-canvas px-3 py-2 sm:px-7 no-print">
          <span className="lg:hidden"><IconButton label="Menu" icon={<List size={22} />} onClick={() => setMenu(true)} /></span>
          {search ? <Search items={groups.flatMap((g) => g.items)} /> : <span className="flex-1" />}
          <span className="ml-auto flex items-center gap-1"><Notifications /><UserMenu /></span>
        </header>
        {under}
        <main id="main">
          <div className="mx-auto max-w-[1280px] space-y-3 px-4 empty:hidden sm:px-7 [&:not(:empty)]:pt-4"><Banners /></div>
          <Suspense fallback={<Loading rows={7} className="mx-auto max-w-[1280px] !px-7 !pt-8" />}>{blocked ?? <Outlet />}</Suspense>
        </main>
      </div>
      <Drawer open={menu} onClose={() => setMenu(false)} title="Menu"><div className="px-3 pb-8"><div className="px-2 pb-4"><SchoolBadge /></div><NavList groups={groups} onNavigate={() => setMenu(false)} /></div></Drawer>
      {bottom.length > 0 && (
        <nav aria-label="Quick" className="fixed inset-x-0 bottom-0 z-30 flex border-t-2 border-ink bg-paper pb-[env(safe-area-inset-bottom)] lg:hidden no-print">
          {bottom.map(({ key, label, to, icon: Icon }) => (
            <NavLink key={key} to={to} end className="relative flex min-w-0 flex-1 flex-col items-center gap-0.5 px-1 pt-2 pb-1.5 text-xs font-medium text-soft no-underline before:absolute before:inset-x-4 before:-top-[2px] before:h-[5px] aria-[current=page]:text-brand aria-[current=page]:before:bg-brand">
              <Icon aria-hidden size={22} /> <span className="max-w-full truncate">{label}</span>
            </NavLink>
          ))}
        </nav>
      )}
    </div>
  );
}
