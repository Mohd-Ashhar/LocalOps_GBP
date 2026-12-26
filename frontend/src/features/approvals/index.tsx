"use client";

import { useCallback, useEffect } from "react";

import { LocationFilter, usePlaceName } from "@/components/location-filter";
import { PageHeader } from "@/components/page-header";
import { KeyHint, Split, useSteps } from "@/components/split";
import { Button, EmptyState, ErrorState, FilterBar, FilterSelect, Pagination, SearchInput, SegmentedControl, Skeleton, Tabs } from "@/components/ui";
import { RunChecks } from "@/features/runs/start";
import { WorkItem } from "@/features/work-item";
import { useWorkItems } from "@/lib/queries";
import { useFilters, useScope, useSession } from "@/lib/session";
import { laneOf, sumOf } from "@/lib/status";

import { Queue } from "./queue";
import { LANE_CHOICES, TYPE_CHOICES, TYPE_FILTERS, viewOf, VIEWS } from "./views";

const SIZE = 200; // also the most that the API approves at once

export function ApprovalsPage() {
  const { get, set } = useFilters();
  const { client, location } = useScope();
  const { clients } = useSession();
  const place = usePlaceName();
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

  const select = useCallback((id: string | null) => set({ item: id }), [set]);
  const move = useSteps(
    items.map((item) => item.id),
    selected,
    select,
  );

  return (
    <>
      <PageHeader
        title="Approval queue"
        about="Nothing reaches Google before a person approves it here, and then publishes it."
        place={place}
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
          <LocationFilter onChange={(place) => narrow({ location: place })} />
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
        <Split
          selected={selected}
          list={
            <Queue
              items={items}
              total={total}
              selected={selected}
              showClient={!client && clients.length > 1}
              waiting={view.key === ""}
              onOpen={select}
            >
              <Pagination
                offset={offset}
                size={SIZE}
                total={total}
                noun={total === 1 ? "item" : "items"}
                onChange={(from) => set({ from: from ? String(from) : null, item: null })}
              />
            </Queue>
          }
          detail={
            <WorkItem
              key={selected}
              id={selected!}
              onNext={() => move(1)}
              onPrevious={() => move(-1)}
              onClose={() => select(null)}
            />
          }
          empty={
            <EmptyState title="Choose an item to see the evidence behind it" icon="approvals">
              <KeyHint />
            </EmptyState>
          }
        />
      )}
    </>
  );
}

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
