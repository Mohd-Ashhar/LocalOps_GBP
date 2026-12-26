"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, type ReactNode } from "react";

import { ErrorState, Skeleton } from "@/components/ui";
import { api, ApiError, type Me } from "./api";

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

/** Filters live in the address bar, so a view can be bookmarked, shared and reached with Back. */
export function useFilters() {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const set = useCallback(
    (changes: Record<string, string | null>) => {
      const next = new URLSearchParams(params);
      for (const [key, value] of Object.entries(changes)) {
        if (value) next.set(key, value);
        else next.delete(key);
      }
      router.replace(`${path}${next.size ? `?${next}` : ""}`, { scroll: false });
    },
    [params, path, router],
  );
  return { get: (key: string) => params.get(key) || null, set };
}

/** What a view keeps when the client changes. Everything else in the address belonged to the client before. */
const KEPT = ["view", "type", "lane", "decision", "replied", "by", "days", "tab"];

/** Which client and location the screen is about. Both live in the address bar, like every other filter. */
export function useScope() {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const client = params.get("client") || null;
  const changeClient = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams();
      if (id) next.set("client", id);
      for (const key of KEPT) if (params.get(key)) next.set(key, params.get(key)!);
      router.push(`${path}${next.size ? `?${next}` : ""}`);
    },
    [params, path, router],
  );
  return { client, location: params.get("location") || null, changeClient };
}
