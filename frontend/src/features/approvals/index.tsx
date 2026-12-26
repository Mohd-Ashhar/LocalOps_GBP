"use client";

import { useCallback, useEffect, useRef } from "react";

import { PageHeader } from "@/components/page-header";
import { Button, EmptyState, ErrorState, FilterBar, FilterSelect, Pagination, SearchInput, SegmentedControl, Skeleton, Tabs } from "@/components/ui";
import { RunChecks } from "@/features/runs/start";
import { WorkItem } from "@/features/work-item";
import { area } from "@/lib/format";
import { useClient, useWorkItems } from "@/lib/queries";
import { useFilters, useScope, useSession } from "@/lib/session";
import { laneOf, sumOf } from "@/lib/status";

import { Queue } from "./queue";
import { LANE_CHOICES, TYPE_CHOICES, TYPE_FILTERS, viewOf, VIEWS } from "./views";

const SIZE = 200; // also the most that the API approves at once

export function ApprovalsPage() {
  const { get, set } = useFilters();
  const { client, location } = useScope();
  const { clients } = useSession();
  const places = useClient(client ?? (clients.length === 1 ? clients[0]!.client_id : null)).data?.locations;
  const kind = get("type") ?? "";
  const lane = get("lane");
  const search = get("search");
  const selected = get("item");
  const view = viewOf(get("view"), get("status"));
  const offset = Number(get("from")) || 0;

  const about = { client_id: client, type: TYPE_FILTERS[kind], location_id: location, search };
  const page = useWorkItems({
    ...about,
    status: view.status,
    has_problems: view.problems,
    lane,
    limit: SIZE,
    offset,
  });
  // The counts per status do not say how many texts need work, so that number is asked for on its own.
  const fixing = useWorkItems({ ...about, status: ["PENDING_REVIEW"], has_problems: true, limit: 1 });
  const items = page.data?.items ?? [];
  const total = page.data?.total ?? 0;
  const counts = page.data?.counts;
  const filtered = Boolean(kind || lane || search || location);
  const narrow = (changes: Record<string, string | null>) => set({ ...changes, item: null, from: null, status: null });

  // Deciding on the last item of the last page leaves that page empty.
  const beyond = page.data !== undefined && !page.isPlaceholderData && offset > 0 && offset >= total;
  useEffect(() => {
    if (beyond) set({ from: null });
  }, [beyond, set]);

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

  // The next item starts at its top, however far the one before was scrolled.
  const detail = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const top = detail.current?.getBoundingClientRect().top ?? 0;
    if (selected && (top < 0 || top > window.innerHeight / 2)) detail.current?.scrollIntoView({ block: "start" });
  }, [selected]);

  const placeName = places?.find((one) => one.location_id === location)?.name;
  return (
    <>
      <PageHeader
        title="Approval queue"
        about="Nothing reaches Google before a person approves it here, and then publishes it."
        place={location && (placeName ? area(placeName) : location)}
      />
      {/* On a small screen an open item takes the whole page, and closing it leads back to the list. */}
      <div className={selected ? "hidden xl:block" : ""}>
        <Tabs
          label="View"
          value={view.key}
          choices={VIEWS.map(({ key, label, status, problems, tone }) => ({
            key,
            label,
            tone,
            count: key === "all" ? undefined : problems ? fixing.data?.total : counts && sumOf(counts, status),
          }))}
          onChange={(key) => narrow({ view: key || null })}
        />
        <FilterBar>
          <SegmentedControl
            label="Type"
            value={kind}
            choices={TYPE_CHOICES}
            onChange={(key) => narrow({ type: key || null, lane: null })}
          />
          {LANE_CHOICES[kind] && (
            <FilterSelect label="Priority" value={lane ?? ""} onChange={(event) => narrow({ lane: event.target.value || null })}>
              <option value="">Any priority</option>
              {LANE_CHOICES[kind].map((name) => (
                <option key={name} value={name}>
                  {laneOf(name).label}
                </option>
              ))}
            </FilterSelect>
          )}
          {places && places.length > 1 && (
            <FilterSelect label="Location" value={location ?? ""} onChange={(event) => narrow({ location: event.target.value || null })}>
              <option value="">Any location</option>
              {places.map((one) => (
                <option key={one.location_id} value={one.location_id}>
                  {area(one.name)}
                </option>
              ))}
            </FilterSelect>
          )}
          <SearchInput
            label="Search titles"
            placeholder="Search by issue, offer or area"
            value={search ?? ""}
            onSearch={(text) => narrow({ search: text || null })}
            className="w-full sm:w-64"
          />
          {filtered && (
            <Button look="ghost" onClick={() => narrow({ type: null, lane: null, location: null, search: null })}>
              Clear filters
            </Button>
          )}
        </FilterBar>
      </div>

      {page.error && <ErrorState error={page.error} retry={() => void page.refetch()} />}
      {page.isPending && <Skeleton rows={8} />}
      {page.data && items.length === 0 && !selected && <Nothing view={view.key} filtered={filtered} />}

      {(items.length > 0 || selected) && (
        <div className="grid items-start gap-5 xl:grid-cols-[23rem_minmax(0,1fr)]">
          <div className={`xl:sticky xl:top-4 ${selected ? "hidden xl:block" : ""}`}>
            <Queue
              items={items}
              total={total}
              selected={selected}
              showClient={!client && clients.length > 1}
              waiting={view.key === ""}
              onOpen={(id) => set({ item: id })}
            >
              <Pagination
                offset={offset}
                size={SIZE}
                total={total}
                noun={total === 1 ? "item" : "items"}
                onChange={(from) => set({ from: from ? String(from) : null, item: null })}
              />
            </Queue>
          </div>
          <div ref={detail} className="min-w-0 scroll-mt-14 lg:scroll-mt-4">
            {selected ? (
              <WorkItem
                key={selected}
                id={selected}
                onNext={() => move(1)}
                onPrevious={() => move(-1)}
                onClose={() => set({ item: null })}
              />
            ) : (
              <div className="hidden xl:block">
                <EmptyState title="Choose an item to see the evidence behind it" icon="approvals">
                  <p>
                    Press <Key>J</Key> for the next item and <Key>K</Key> for the one before.
                  </p>
                </EmptyState>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

const Key = ({ children }: { children: string }) => (
  <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-sans text-meta font-medium text-ink">{children}</kbd>
);

const NOTHING: Record<string, [string, string]> = {
  "": ["The queue is clear", "New proposals appear here after a run."],
  escalated: ["Nothing is escalated", "Reviews that name an injury, a legal threat or similar appear here, for an admin."],
  fixing: ["No text needs fixing", "Texts that failed a check, or could not be checked, appear here."],
  questions: ["No open questions", "Items that somebody asked a question about wait here for the answer."],
  approved: ["Nothing waits to be published", "Approved items stay here until somebody publishes them."],
  publishing: ["Nothing is on its way to Google", "Items appear here between your click on publish and Google's answer."],
  done: ["Nothing has been published", "This also lists simulated items, which were recorded and never sent."],
  rejected: ["Nothing was rejected", "Rejected items stay here with their reason. You can reopen them."],
  all: ["No proposals yet", "They appear here after the first run."],
};

function Nothing({ view, filtered }: { view: string; filtered: boolean }) {
  if (filtered) return <EmptyState title="Nothing matches these filters" icon="search">Clear a filter to see more.</EmptyState>;
  const [title, text] = NOTHING[view] ?? NOTHING[""]!;
  return (
    <EmptyState title={title} icon="check" action={view === "" ? <RunChecks /> : undefined}>
      {text}
    </EmptyState>
  );
}
