import { type ReactNode, Suspense, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";
import { Wordmark } from "../app/brand";
import { homeOf, useSession } from "../lib/session";
import { useTitle } from "../lib/data";
import { IconButton, LinkButton, Loading } from "../ui/basic";
import { Drawer } from "../ui/feedback";
import { List } from "../ui/icons";

const LINKS: [string, string][] = [["/features", "Features"], ["/erp", "School ERP"], ["/lms", "Learning"], ["/pricing", "Pricing"], ["/about", "About"], ["/contact", "Contact"]];

export function SiteLayout() {
  const { me } = useSession();
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); setOpen(false); }, [pathname]);
  const account = me ? <LinkButton look="primary" to={homeOf(me)}>Open Satrika</LinkButton> : <><LinkButton look="quiet" to="/login">Sign in</LinkButton><LinkButton look="primary" to="/register">Register your school</LinkButton></>;
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-ink focus:px-3 focus:py-2 focus:text-white">Skip to content</a>
      <header className="sticky top-0 z-30 border-b border-line bg-canvas">
        <div className="mx-auto flex max-w-[1240px] items-center gap-6 px-4 py-3 sm:px-8">
          <Link to="/" aria-label="Satrika home" className="no-underline"><Wordmark size={28} /></Link>
          <nav aria-label="Main" className="hidden flex-1 gap-1 lg:flex">{LINKS.map(([to, label]) => <NavLink key={to} to={to} className="rounded-md px-3 py-2 font-medium text-soft no-underline hover:text-ink aria-[current=page]:font-semibold aria-[current=page]:text-ink">{label}</NavLink>)}</nav>
          <div className="ml-auto hidden gap-2 sm:flex">{account}</div>
          <span className="ml-auto sm:ml-0 lg:hidden"><IconButton label="Menu" icon={<List size={22} />} onClick={() => setOpen(true)} /></span>
        </div>
      </header>
      <main id="main" className="flex-1"><Suspense fallback={<Loading className="mx-auto max-w-[1240px] !px-8 !py-16" />}><Outlet /></Suspense></main>
      <Footer />
      <Drawer open={open} onClose={() => setOpen(false)} title="Menu"><nav aria-label="Main" className="px-3 pb-6">{LINKS.map(([to, label]) => <NavLink key={to} to={to} className="nav-link text-lg">{label}</NavLink>)}<div className="mt-5 grid gap-2 px-2">{account}</div></nav></Drawer>
    </div>
  );
}

function Footer() {
  return (
    <footer className="border-t-[3px] border-ink bg-panel">
      <div className="mx-auto grid max-w-[1240px] gap-8 px-4 py-10 sm:px-8 md:grid-cols-[minmax(0,1.4fr)_repeat(2,minmax(0,1fr))]">
        <div><Wordmark size={26} /><p className="mt-3 max-w-[42ch] text-soft">School ERP and learning in one place, made for Indian schools.</p><p className="mt-3 max-w-[52ch] text-xs text-soft">Satrika is not approved by, affiliated with or endorsed by any school board or government body. Board names are used only to say which rules a profile is based on.</p></div>
        <nav aria-label="Product"><p className="mb-2 font-semibold">Product</p><ul className="space-y-1.5">{[...LINKS.slice(0, 4), ["/demo", "Ask for a demo"]].map(([to, label]) => <li key={to}><Link to={to} className="text-soft no-underline hover:text-ink hover:underline">{label}</Link></li>)}</ul></nav>
        <nav aria-label="Company"><p className="mb-2 font-semibold">Company</p><ul className="space-y-1.5">{[["/about", "About"], ["/contact", "Contact"], ["/terms", "Terms"], ["/privacy", "Privacy"], ["/verify", "Check a certificate"]].map(([to, label]) => <li key={to}><Link to={to} className="text-soft no-underline hover:text-ink hover:underline">{label}</Link></li>)}</ul></nav>
      </div>
    </footer>
  );
}

/** The heading block shared by every inner page. */
export function SiteHead({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  useTitle(title);
  return <div className="mx-auto max-w-[1240px] px-4 pt-12 sm:px-8 sm:pt-16"><div className="border-t-[6px] border-ink pt-6"><h1 className="max-w-[18ch] !text-4xl !leading-[1.08] sm:!text-5xl">{title}</h1>{children && <div className="mt-4 max-w-[62ch] text-lg leading-8 text-soft">{children}</div>}{action && <div className="mt-6 flex flex-wrap gap-2">{action}</div>}</div></div>;
}
