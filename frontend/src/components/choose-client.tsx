"use client";

import type { ReactNode } from "react";

import { useScope, useSession } from "@/lib/session";

import { Icon } from "./ui";

/** For pages that are about one client. It never picks one silently, so nobody changes the wrong client. */
export function ChooseClient({ children }: { children: (client: string) => ReactNode }) {
  const { client, changeClient } = useScope();
  const { clients } = useSession();
  const only = clients.length === 1 ? clients[0]!.client_id : null;
  const chosen = client ?? only;
  if (chosen) return children(chosen);
  return (
    <section aria-label="Choose a client">
      <p className="mb-3 text-muted">This page is about one client. Which one?</p>
      <ul className="grid max-w-xl divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface">
        {clients.map((one) => (
          <li key={one.client_id}>
            <button
              type="button"
              onClick={() => changeClient(one.client_id)}
              className="flex w-full items-center justify-between px-4 py-3 text-left font-medium hover:bg-subtle"
            >
              {one.client_name}
              <Icon name="right" className="size-4 text-muted" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
