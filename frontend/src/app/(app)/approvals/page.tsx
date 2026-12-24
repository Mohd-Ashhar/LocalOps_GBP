"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { ItemView } from "@/components/item-view";
import { Button, Empty, Failed, LaneTag, Loading, PageHead, StatusTag, Tag } from "@/components/ui";
import { api, query, type ItemSummary, type Schemas } from "@/lib/api";
import { LANES, showWeekday, STATUSES, TYPES } from "@/lib/format";
import { useFilters, useSession } from "@/lib/session";

const TYPE_FILTERS: Record<string, string[]> = {
  replies: ["review_reply"],
  posts: ["post", "hours_post"],
  fixes: ["listing_fix"],
};
const TABS = [
  { key: "", label: "Everything" },
  { key: "replies", label: "Replies" },
  { key: "posts", label: "Posts" },
  { key: "fixes", label: "Listing fixes" },
];
const OPEN = ["PENDING_REVIEW", "CLARIFICATION", "ESCALATED"];
const LANE_CHOICES: Record<string, string[]> = {
  replies: ["escalate_now", "flag_fake", "needs_human", "auto_approve"],
  posts: ["confirm", "ready"],
  fixes: ["high", "medium", "low"],
};

export default function ApprovalsPage() {
  const { get, set } = useFilters();
  const me = useSession();
  const queries = useQueryClient();
  const kind = get("type") ?? "";
  const status = get("status") ?? "";
  const selected = get("item");
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [notice, setNotice] = useState<string | null>(null);

  const filters = {
    client_id: get("client"),
    type: TYPE_FILTERS[kind],
    status: status || null,
    lane: get("lane"),
    location_id: get("location"),
    search: get("search"),
    limit: 300,
  };
  const page = useQuery({
    queryKey: ["work-items", filters],
    queryFn: () => api.get<Schemas["ItemPage"]>(`/work-items${query(filters)}`),
    placeholderData: (previous) => previous,
  });
  const items = page.data?.items ?? [];
  const counts = page.data?.counts ?? {};
  const waiting = OPEN.reduce((sum, name) => sum + (counts[name] ?? 0), 0);
  const chosen = items.filter((item) => ticked.has(item.id) && item.bulk_ok);
  const simple = items.filter((item) => item.bulk_ok);

  const bulk = useMutation({
    mutationFn: (list: ItemSummary[]) =>
      api.post<Schemas["BulkResult"][]>("/work-items/bulk-approve", {
        items: list.map((item) => ({ id: item.id, version_no: item.current_version })),
      }),
    onSuccess: (results) => {
      const done = results.filter((result) => result.approved).length;
      const refused = results.length - done;
      setNotice(`Approved ${done}.${refused ? ` ${refused} could not be approved: ${results.find((r) => !r.approved)?.message}.` : ""}`);
      setTicked(new Set());
      void queries.invalidateQueries();
    },
  });

  // A decided item leaves the list. Its place is remembered so that "next" carries on from there.
  const place = useRef(0);
  const index = items.findIndex((item) => item.id === selected);
  useEffect(() => {
    if (index >= 0) place.current = index;
  }, [index]);
  const move = useCallback(
    (step: number) => {
      const wanted = index >= 0 ? index + step : place.current + Math.min(step, 0);
      const next = items[Math.min(items.length - 1, Math.max(0, wanted))];
      if (next) set({ item: next.id });
    },
    [items, index, set],
  );
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement && event.target.closest("input, textarea, select, dialog");
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "j") move(1);
      if (event.key === "k") move(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [move]);

  return (
    <>
      <PageHead title="Approvals">
        <input
          type="search"
          aria-label="Search titles"
          placeholder="Search by issue, offer or area"
          defaultValue={get("search") ?? ""}
          onKeyDown={(event) => event.key === "Enter" && set({ search: event.currentTarget.value, item: null })}
          onBlur={(event) => event.target.value !== (get("search") ?? "") && set({ search: event.target.value, item: null })}
          className="field w-64"
        />
        <select
          aria-label="Status"
          value={status}
          onChange={(event) => set({ status: event.target.value || null, item: null })}
          className="field"
        >
          <option value="">Waiting ({waiting})</option>
          {Object.entries(STATUSES).map(([value, label]) => (
            <option key={value} value={value}>
              {label} ({counts[value] ?? 0})
            </option>
          ))}
        </select>
        {LANE_CHOICES[kind] && (
          <select
            aria-label="Priority"
            value={get("lane") ?? ""}
            onChange={(event) => set({ lane: event.target.value || null, item: null })}
            className="field"
          >
            <option value="">Any priority</option>
            {LANE_CHOICES[kind].map((lane) => (
              <option key={lane} value={lane}>
                {LANES[lane]}
              </option>
            ))}
          </select>
        )}
      </PageHead>

      <div role="group" aria-label="Type" className="mb-4 flex flex-wrap gap-x-5 gap-y-1 border-b border-line">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            aria-pressed={kind === tab.key}
            onClick={() => set({ type: tab.key || null, lane: null, item: null })}
            className={`-mb-px border-b-3 pb-2 ${kind === tab.key ? "border-rind font-semibold" : "border-transparent text-quiet hover:text-ink"}`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {page.error && <Failed error={page.error} retry={() => void page.refetch()} />}
      {bulk.error && <Failed error={bulk.error} />}
      {page.isPending && <Loading />}
      {page.data && items.length === 0 && !selected && <NothingHere filtered={Boolean(kind || status || get("search") || get("lane"))} />}

      {(items.length > 0 || selected) && (
        <div className="grid items-start gap-6 xl:grid-cols-[21rem_minmax(0,1fr)]">
          <section aria-label="Queue" className={selected ? "hidden xl:block" : ""}>
            {me.role !== "viewer" && simple.length > 0 && (
              <div className="flex min-h-11 items-center justify-between gap-2 pb-2">
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    className="size-4 accent-rind"
                    checked={chosen.length === simple.length}
                    onChange={(event) =>
                      setTicked(new Set(event.target.checked ? simple.map((item) => item.id) : []))
                    }
                  />
                  Select the {simple.length} that passed every check
                </label>
                {chosen.length > 0 && (
                  <Button look="main" disabled={bulk.isPending} onClick={() => bulk.mutate(chosen)}>
                    Approve {chosen.length}
                  </Button>
                )}
              </div>
            )}
            {notice && (
              <p role="status" className="mb-2 bg-leaf-soft px-3 py-2 text-leaf">
                {notice}
              </p>
            )}
            <ul className="overflow-y-auto border-t border-line xl:max-h-[calc(100dvh-15rem)]">
              {items.map((item) => (
                <QueueRow
                  key={item.id}
                  item={item}
                  open={item.id === selected}
                  ticked={ticked.has(item.id)}
                  canTick={me.role !== "viewer"}
                  onOpen={() => set({ item: item.id })}
                  onTick={(on) =>
                    setTicked((old) => {
                      const next = new Set(old);
                      if (on) next.add(item.id);
                      else next.delete(item.id);
                      return next;
                    })
                  }
                />
              ))}
            </ul>
          </section>
          {selected ? (
            <ItemView key={selected} id={selected} onNext={() => move(1)} onClose={() => set({ item: null })} />
          ) : (
            <div className="hidden xl:block">
              <Empty title="Choose an item to see the evidence behind it">
                Use the J and K keys to move through the queue.
              </Empty>
            </div>
          )}
        </div>
      )}
    </>
  );
}

function NothingHere({ filtered }: { filtered: boolean }) {
  return filtered ? (
    <Empty title="Nothing matches these filters">Clear a filter to see more.</Empty>
  ) : (
    <Empty title="The queue is clear">
      New proposals appear here after a run. You can start one from Operations.
    </Empty>
  );
}

function QueueRow({
  item,
  open,
  ticked,
  canTick,
  onOpen,
  onTick,
}: {
  item: ItemSummary;
  open: boolean;
  ticked: boolean;
  canTick: boolean;
  onOpen: () => void;
  onTick: (on: boolean) => void;
}) {
  return (
    <li className={`flex gap-2.5 border-b border-line py-3 pr-3 pl-2.5 ${open ? "bg-white shadow-[inset_4px_0_0_var(--color-rind)]" : ""}`}>
      <span className="w-4 pt-0.5">
        {canTick && item.bulk_ok && (
          <input
            type="checkbox"
            aria-label={`Select ${item.title}`}
            className="size-4 accent-rind"
            checked={ticked}
            onChange={(event) => onTick(event.target.checked)}
          />
        )}
      </span>
      <button type="button" onClick={onOpen} aria-current={open || undefined} className="min-w-0 flex-1 text-left">
        <span className="block font-semibold">{item.title}</span>
        <span className="mt-0.5 line-clamp-2 text-quiet">{item.preview || "No draft yet"}</span>
        <span className="mt-1.5 flex flex-wrap gap-1.5">
          <LaneTag lane={item.lane} />
          {!["PENDING_REVIEW", "ESCALATED"].includes(item.status) && <StatusTag status={item.status} />}
          {item.status === "ESCALATED" && item.lane !== "escalate_now" && <StatusTag status={item.status} />}
          {item.problems > 0 && <Tag tone="alarm">Needs editing</Tag>}
          {item.due && <Tag>{showWeekday(item.due)}</Tag>}
          <span className="sr-only">{TYPES[item.type]}</span>
        </span>
      </button>
    </li>
  );
}
