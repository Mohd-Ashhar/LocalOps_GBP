"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";

import { Mark } from "@/components/mark";
import { api } from "@/lib/api";
import { useFilters, useSession } from "@/lib/session";

const PAGES = [
  { href: "/", label: "Today" },
  { href: "/approvals", label: "Approvals" },
  { href: "/listings", label: "Listings" },
  { href: "/reviews", label: "Reviews" },
  { href: "/content", label: "Content" },
  { href: "/clients", label: "Clients" },
  { href: "/operations", label: "Operations" },
  { href: "/evaluation", label: "Evaluation", admin: true },
  { href: "/settings", label: "Settings", admin: true },
];

export function Shell({ children }: { children: ReactNode }) {
  const me = useSession();
  const path = usePathname();
  const router = useRouter();
  const queries = useQueryClient();
  const filters = useFilters();
  const client = filters.get("client");
  const current = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest", inline: "nearest" }); // the menu scrolls sideways on a phone
  }, [path]);
  const signOut = useMutation({
    mutationFn: () => api.post("/auth/logout"),
    onSettled: () => {
      queries.clear();
      router.replace("/login");
    },
  });

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[13.5rem_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-white focus:p-3">
        Skip to content
      </a>
      <aside className="on-rind flex flex-col gap-4 bg-rind px-4 py-4 text-white lg:sticky lg:top-0 lg:h-dvh lg:gap-7 lg:py-6">
        <div className="flex items-center justify-between px-2">
          <Mark />
        </div>
        <label className="block px-2">
          <span className="mb-1 block text-[13px] text-white/70">Client</span>
          <select
            value={client ?? ""}
            onChange={(event) => filters.set({ client: event.target.value || null, item: null, location: null })}
            className="w-full rounded-md border border-white/25 bg-rind-deep px-2.5 py-1.5"
          >
            <option value="">All my clients</option>
            {me.clients.map((c) => (
              <option key={c.client_id} value={c.client_id}>
                {c.client_name}
              </option>
            ))}
          </select>
        </label>
        <nav aria-label="Main" className="flex gap-1 overflow-x-auto lg:flex-col">
          {PAGES.filter((page) => !page.admin || me.role === "admin").map((page) => {
            const here = page.href === "/" ? path === "/" : path.startsWith(page.href);
            return (
              <Link
                key={page.href}
                ref={here ? current : undefined}
                href={client ? `${page.href}?client=${client}` : page.href}
                aria-current={here ? "page" : undefined}
                className={`rounded-md px-2.5 py-1.5 whitespace-nowrap ${
                  here ? "bg-white font-semibold text-rind" : "text-white/85 hover:bg-rind-deep hover:text-white"
                }`}
              >
                {page.label}
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center justify-between gap-3 px-2 lg:mt-auto lg:block">
          <Link href="/account" className="block rounded-md underline-offset-3 hover:underline">
            <span className="sr-only">Your account: </span>
            {me.name}
            <span className="block text-[13px] text-white/70">{me.email}</span>
          </Link>
          <button type="button" onClick={() => signOut.mutate()} className="underline underline-offset-3 lg:mt-2">
            Sign out
          </button>
        </div>
      </aside>
      <main id="main" className="min-w-0 px-4 py-6 md:px-8">
        {children}
      </main>
    </div>
  );
}
