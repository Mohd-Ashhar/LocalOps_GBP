import { useQueries, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";

import { api, query, type Run, type Schemas } from "./api";
import { useSession } from "./session";
import { ACTIVE_RUNS } from "./status";

/** Every request that more than one screen makes, with the key it is kept under. */
type ItemFilters = {
  client_id?: string | null;
  location_id?: string | null;
  type?: string[];
  status?: string[];
  lane?: string | null;
  has_problems?: boolean;
  search?: string | null;
  limit?: number;
  offset?: number;
};

export const useOverview = () =>
  useQuery({ queryKey: ["overview"], queryFn: () => api.get<Schemas["Overview"]>("/overview"), refetchInterval: 60_000 });

export const useWorkItems = (filters: ItemFilters, enabled = true) =>
  useQuery({
    queryKey: ["work-items", filters] as const,
    queryFn: () => api.get<Schemas["ItemPage"]>(`/work-items${query(filters)}`),
    // A filter keeps the old list until the new one is there. Another client's items are never shown in its place.
    placeholderData: (previous, before) => (before?.queryKey[1].client_id === filters.client_id ? previous : undefined),
    enabled,
  });

export const useListings = (client: string | null) =>
  useQuery({
    queryKey: ["listings", client],
    queryFn: () => api.get<Schemas["ListingsPage"]>(`/listings${query({ client_id: client })}`),
  });

export const useContent = (client: string | null) =>
  useQuery({
    queryKey: ["content", client],
    queryFn: () => api.get<Schemas["ContentPage"]>(`/content${query({ client_id: client })}`),
  });

const isActive = (run: Run) => ACTIVE_RUNS.includes(run.status);

export function useRuns(client: string | null) {
  const queries = useQueryClient();
  const answer = useQuery({
    queryKey: ["runs", client],
    queryFn: () => api.get<Run[]>(`/runs${query({ client_id: client })}`),
    // Progress is only worth asking for while something is running.
    refetchInterval: (state) => (state.state.data?.some(isActive) ? 1500 : 60_000),
  });
  // A run that has just ended changed the work, so every list and count is read again.
  const going = useRef<string[]>([]);
  useEffect(() => {
    const now = answer.data?.filter(isActive).map((run) => run.id) ?? [];
    if (going.current.some((id) => !now.includes(id))) refreshWork(queries);
    going.current = now;
  }, [answer.data, queries]);
  return answer;
}

export const useConfirmations = () =>
  useQuery({
    queryKey: ["confirmations"],
    queryFn: () => api.get<Schemas["ConfirmationOut"][]>("/confirmations"),
    refetchInterval: 30_000,
  });

const clientQuery = (id: string) => ({
  queryKey: ["client", id],
  queryFn: () => api.get<Schemas["ClientDetail"]>(`/clients/${encodeURIComponent(id)}`),
});
const googleQuery = (id: string) => ({
  queryKey: ["google", id],
  queryFn: () => api.get<Schemas["GoogleOut"]>(`/clients/${encodeURIComponent(id)}/google`),
});

export const useClient = (id: string | null | undefined) => useQuery({ ...clientQuery(id ?? ""), enabled: Boolean(id) });

/** One request per client, because no route answers for all of them. */
export function useClientDetails(client: string | null) {
  return useQueries({ queries: useClientIds(client).map(clientQuery) });
}

export function useGoogleStates(client: string | null) {
  const ids = useClientIds(client);
  return useQueries({ queries: ids.map(googleQuery) }).map((state, index) => ({ ...state, client_id: ids[index]! }));
}

export function useClientIds(client: string | null): string[] {
  const { clients } = useSession();
  return client ? [client] : clients.map((one) => one.client_id);
}

const WORK = ["work-items", "overview", "content", "reviews", "listings", "feedback"];

/** After a decision, every list and count that it may have changed. */
export const refreshWork = (queries: QueryClient) =>
  WORK.forEach((name) => void queries.invalidateQueries({ queryKey: [name] }));

export function useRefreshAll() {
  const queries = useQueryClient();
  return useCallback(() => queries.invalidateQueries(), [queries]);
}
