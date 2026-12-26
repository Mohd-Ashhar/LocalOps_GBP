"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, type ReactNode } from "react";

import { ErrorState, Skeleton } from "@/components/ui";
import { api, ApiError, type Me } from "./api";
import { clientHref } from "./navigation";

const SessionContext = createContext<Me | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { data, error, refetch } = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/me") });
  const signedOut = error instanceof ApiError && error.status === 401;
  useEffect(() => {
    if (!signedOut) return;
    const here = window.location.pathname + window.location.search;
    router.replace(here === "/" ? "/login" : `/login?next=${encodeURIComponent(here)}`);
  }, [signedOut, router]);
  if (error && !signedOut) return <div className="p-8"><ErrorState error={error} retry={() => void refetch()} /></div>;
  if (!data) return <div className="max-w-3xl p-8"><Skeleton /></div>;
  return <SessionContext value={data}>{children}</SessionContext>;
}

export function useSession(): Me & { clientName: (id: string) => string } {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider above it");
  const clientName = (id: string) => session.clients.find((c) => c.client_id === id)?.client_name ?? id;
  return { ...session, clientName };
}

/** A change that is on its way to the address bar. A second change right after it must build on it, not undo it. */
let coming: { from: string; to: string } | null = null;

/** Filters live in the address bar, so a view can be bookmarked, shared and reached with Back. */
export function useFilters() {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const from = `${path}?${params}`;
  useEffect(() => {
    coming = null;
  }, [from]);
  const set = useCallback(
    (changes: Record<string, string | null>) => {
      const next = new URLSearchParams(coming?.from === from ? coming.to : params);
      for (const [key, value] of Object.entries(changes)) {
        if (value) next.set(key, value);
        else next.delete(key);
      }
      coming = { from, to: next.toString() };
      router.replace(`${path}${next.size ? `?${next}` : ""}`, { scroll: false });
    },
    [from, params, path, router],
  );
  return { get: (key: string) => params.get(key) || null, set };
}

/** For pages that are about one client: the chosen one, or the only one this person has. Never a silent guess. */
export function useOneClient(): string | null {
  const { client } = useScope();
  const { clients } = useSession();
  return client ?? (clients.length === 1 ? clients[0]!.client_id : null);
}

/** What a view keeps when the client changes. Everything else in the address belonged to the client before. */
const KEPT = ["view", "type", "lane", "decision", "replied", "by", "severity", "days", "tab", "show"];

/** Which client and location the screen is about. Both live in the address bar, like every other filter. */
export function useScope() {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  // On a client's own pages the address itself names the client, and nothing can contradict it.
  const [, ofPath, section = "", place] = /^\/clients\/([^/]+)(?:\/([^/]+))?(?:\/([^/]+))?/.exec(path) ?? [];
  const client = ofPath ? decodeURIComponent(ofPath) : params.get("client") || null;
  const changeClient = useCallback(
    (id: string | null) => {
      if (path.startsWith("/clients")) return router.push(id ? clientHref(id, section) : "/clients");
      const next = new URLSearchParams();
      if (id) next.set("client", id);
      for (const key of KEPT) if (params.get(key)) next.set(key, params.get(key)!);
      router.push(`${path}${next.size ? `?${next}` : ""}`);
    },
    [params, path, router, section],
  );
  return { client, location: place ? decodeURIComponent(place) : params.get("location") || null, changeClient };
}
