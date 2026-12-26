"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

import { Mark } from "@/components/mark";
import { IconButton } from "@/components/ui";

import { Sidebar } from "./sidebar";

const REMEMBERED = "localops-menu";

export function Shell({ children }: { children: ReactNode }) {
  // This only ever renders in the browser, after the session is known.
  const [slim, setSlim] = useState(() => localStorage.getItem(REMEMBERED) === "slim");
  const [open, setOpen] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!open) return drawer.current?.close();
    drawer.current?.showModal();
    drawer.current?.querySelector("[aria-current=page]")?.scrollIntoView({ block: "nearest" });
  }, [open]);
  useEffect(() => {
    // A drawer that stays open would cover the page once the window is wide enough for the real menu.
    const wide = window.matchMedia("(min-width: 1024px)");
    const close = () => setOpen(false);
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);
  const change = () => {
    localStorage.setItem(REMEMBERED, slim ? "wide" : "slim");
    setSlim(!slim);
  };

  return (
    <div className={`min-h-dvh lg:grid ${slim ? "lg:grid-cols-[3.5rem_minmax(0,1fr)]" : "lg:grid-cols-[15rem_minmax(0,1fr)]"}`}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:bg-surface focus:p-3">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line bg-subtle lg:flex">
        <Sidebar slim={slim} onSlim={change} />
      </aside>
      <header className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-line bg-surface px-3 lg:hidden">
        <IconButton icon="menu" label="Open the menu" onClick={() => setOpen(true)} />
        <Mark />
      </header>
      <dialog
        ref={drawer}
        aria-label="Menu"
        onClose={() => setOpen(false)}
        onClick={(event) => event.target === drawer.current && setOpen(false)}
        className="m-0 h-dvh max-h-none w-[min(18rem,85vw)] max-w-none bg-subtle p-0 text-ink shadow-float lg:hidden"
      >
        {open && (
          <div className="flex h-full flex-col">
            <Sidebar onLeave={() => setOpen(false)} />
          </div>
        )}
      </dialog>
      <main id="main" className="min-w-0 px-4 py-5 md:px-8 md:py-6">
        <div className="mx-auto max-w-[100rem]">{children}</div>
      </main>
    </div>
  );
}
