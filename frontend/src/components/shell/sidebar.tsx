"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

import { Mark } from "@/components/mark";
import { Count, Icon, IconButton } from "@/components/ui";
import { api, query } from "@/lib/api";
import { isHere, NAVIGATION, type Page } from "@/lib/navigation";
import { useConfirmations, useOverview } from "@/lib/queries";
import { useScope, useSession } from "@/lib/session";

/** `slim` shows only the icons. `onLeave` closes the drawer on small screens. */
export function Sidebar({ slim = false, onSlim, onLeave }: { slim?: boolean; onSlim?: () => void; onLeave?: () => void }) {
  const me = useSession();
  const path = usePathname();
  const { client } = useScope();
  const counts = useCounts(client);
  return (
    <>
      <div className={`flex h-14 shrink-0 items-center ${slim ? "justify-center" : "justify-between pr-2 pl-4"}`}>
        {!slim && <Mark />}
        {onSlim && <IconButton icon={slim ? "expand" : "collapse"} label={slim ? "Expand the menu" : "Collapse the menu"} onClick={onSlim} />}
        {onLeave && <IconButton icon="close" label="Close the menu" onClick={onLeave} />}
      </div>
      <ClientSwitcher slim={slim} onExpand={onSlim} />
      <nav aria-label="Main" className="min-h-0 flex-1 overflow-y-auto px-2 py-3">
        {NAVIGATION.filter((group) => !group.admin || me.role === "admin").map((group) => (
          <div key={group.label} role="group" aria-label={group.label} className="mb-4 last:mb-0">
            <p aria-hidden className={`mb-1 px-2 text-meta font-medium text-muted ${slim ? "hidden" : ""}`}>
              {group.label}
            </p>
            {group.pages.map((page) => (
              <Item
                key={page.href}
                page={page}
                here={isHere(path, page.href)}
                href={`${page.href}${query({ client })}`}
                slim={slim}
                count={page.count && counts[page.count]}
                onLeave={onLeave}
              />
            ))}
          </div>
        ))}
      </nav>
      <Person slim={slim} onLeave={onLeave} />
    </>
  );
}

type Waiting = { number: number; urgent: boolean; says: string };

function useCounts(client: string | null): Record<"approvals" | "assistants", Waiting | null> {
  const overview = useOverview();
  const requests = useConfirmations();
  const rows = overview.data?.clients.filter((row) => !client || row.client_id === client) ?? [];
  const waiting = rows.reduce((sum, row) => sum + row.waiting, 0);
  const escalated = rows.reduce((sum, row) => sum + row.escalated, 0);
  const asked = requests.data?.length ?? 0;
  return {
    approvals: waiting ? { number: waiting, urgent: escalated > 0, says: `${waiting} waiting, ${escalated} escalated` } : null,
    assistants: asked ? { number: asked, urgent: false, says: `${asked} waiting for your confirmation` } : null,
  };
}

function Item({
  page,
  here,
  href,
  slim,
  count,
  onLeave,
}: {
  page: Page;
  here: boolean;
  href: string;
  slim: boolean;
  count?: Waiting | null;
  onLeave?: () => void;
}) {
  const link = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (here) link.current?.scrollIntoView({ block: "nearest" });
  }, [here]);
  const about = `count-${page.count}`;
  return (
    <div className="relative">
      <Link
        ref={link}
        href={href}
        onClick={onLeave}
        aria-current={here ? "page" : undefined}
        aria-label={slim ? page.label : undefined}
        aria-describedby={count ? about : undefined}
        title={slim ? page.label : undefined}
        className={`tap flex h-8 items-center gap-2.5 rounded-md px-2 transition-colors ${slim ? "justify-center" : ""} ${
          here ? "bg-accent-soft font-semibold text-accent" : "text-neutral hover:bg-line/60 hover:text-ink"
        }`}
      >
        <Icon name={page.icon} />
        {!slim && <span className="flex-1 truncate">{page.label}</span>}
        {count && !slim && (
          <span aria-hidden className="flex">
            <Count of={count.number} tone={count.urgent ? "danger" : here ? "accent" : "neutral"} />
          </span>
        )}
      </Link>
      {count && slim && (
        <span className={`absolute top-1 right-2 size-2 rounded-full ${count.urgent ? "bg-danger" : "bg-accent"}`} />
      )}
      {count && (
        <span id={about} className="sr-only">
          {count.says}
        </span>
      )}
    </div>
  );
}

function ClientSwitcher({ slim, onExpand }: { slim: boolean; onExpand?: () => void }) {
  const { clients, clientName } = useSession();
  const { client, changeClient } = useScope();
  if (slim) {
    return (
      <div className="flex justify-center border-b border-line pb-3">
        <IconButton
          icon="clients"
          label={`Client: ${client ? clientName(client) : "All my clients"}. Expand the menu to change it`}
          onClick={onExpand}
          className={client ? "bg-accent-soft text-accent" : ""}
        />
      </div>
    );
  }
  const known = !client || clients.some((one) => one.client_id === client);
  return (
    <div className="border-b border-line px-3 pb-3">
      <label>
        <span className="mb-1 block px-1 text-meta font-medium text-muted">Client</span>
        <select value={client ?? ""} onChange={(event) => changeClient(event.target.value || null)} className="field w-full font-medium">
          <option value="">All my clients</option>
          {!known && <option value={client}>Not one of your clients</option>}
          {clients.map((one) => (
            <option key={one.client_id} value={one.client_id}>
              {one.client_name}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

const ROLES: Record<string, string> = { admin: "Admin", csm: "CSM", viewer: "Viewer, can read only" };

function Person({ slim, onLeave }: { slim: boolean; onLeave?: () => void }) {
  const me = useSession();
  const router = useRouter();
  const queries = useQueryClient();
  const signOut = useMutation({
    mutationFn: () => api.post("/auth/logout"),
    onSettled: () => {
      queries.clear();
      router.replace("/login");
    },
  });
  return (
    <div className={`flex shrink-0 items-center gap-1 border-t border-line p-2 ${slim ? "flex-col" : ""}`}>
      <Link
        href="/account"
        onClick={onLeave}
        aria-label={`Your account: ${me.name}`}
        title={slim ? me.name : undefined}
        className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md p-1.5 hover:bg-line/60"
      >
        <span aria-hidden className="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent text-meta font-semibold text-white">
          {me.name.slice(0, 1).toUpperCase()}
        </span>
        {!slim && (
          <span className="min-w-0">
            <span className="block truncate font-medium">{me.name}</span>
            <span className="block truncate text-meta text-muted">{ROLES[me.role]}</span>
          </span>
        )}
      </Link>
      <IconButton icon="signOut" label="Sign out" disabled={signOut.isPending} onClick={() => signOut.mutate()} />
    </div>
  );
}
