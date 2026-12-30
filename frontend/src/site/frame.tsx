import type { ReactNode } from "react";
import { Link } from "react-router";
import { Wordmark } from "../app/brand";
import { useTitle } from "../lib/data";

/** One centred sheet hanging from the line, for every signed-out task. */
export function AuthFrame({ title, intro, children, wide }: { title: string; intro?: ReactNode; children: ReactNode; wide?: boolean }) {
  useTitle(title);
  return (
    <div className="flex min-h-dvh flex-col items-center px-4 py-8 sm:py-14">
      <Link to="/" aria-label="Satrika home" className="mb-7 no-underline"><Wordmark size={34} /></Link>
      <main className={`w-full ${wide ? "max-w-2xl" : "max-w-md"} hang bg-paper pt-6 pb-1`}>
        <h1 className="px-5">{title}</h1>
        {intro && <div className="mt-1 mb-4 px-5 text-soft">{intro}</div>}
        <div className={intro ? "" : "mt-4"}>{children}</div>
      </main>
    </div>
  );
}
