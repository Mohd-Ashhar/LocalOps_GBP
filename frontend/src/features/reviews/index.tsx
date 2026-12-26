"use client";

import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";

import { Download } from "@/components/download";
import { Stars } from "@/components/facts";
import { LocationFilter, usePlaceName } from "@/components/location-filter";
import { PageHeader } from "@/components/page-header";
import { KeyHint, ListPanel, ListRow, Split, useSteps } from "@/components/split";
import { LaneBadge, StateBadge } from "@/components/status";
import { Badge, Button, EmptyState, ErrorState, FilterBar, FilterSelect, Pagination, Skeleton, Tabs, type Tone } from "@/components/ui";
import { RunChecks } from "@/features/runs/start";
import { api, query, type Schemas } from "@/lib/api";
import { area, showDate } from "@/lib/format";
import { useFilters, useScope, useSession } from "@/lib/session";
import { laneOf } from "@/lib/status";

import { ReviewDetail } from "./detail";

export const DECISIONS: { key: string; tone: Tone }[] = [
  { key: "escalate_now", tone: "danger" },
  { key: "flag_fake", tone: "warning" },
  { key: "needs_human", tone: "warning" },
  { key: "auto_approve", tone: "neutral" },
];
const SIZE = 50;

export function useReviews(filters: { client_id: string | null; location_id?: string | null; decision?: string; replied?: string | null; limit: number; offset?: number }) {
  return useQuery({
    queryKey: ["reviews", filters] as const,
    queryFn: () => api.get<Schemas["ReviewsPage"]>(`/reviews${query(filters)}`),
    placeholderData: (previous, before) =>
      before?.queryKey[1].client_id === filters.client_id ? previous : undefined,
  });
}

/** Reviews in the order they came in, sorted into four lanes by how much a person has to look at them. */
export function ReviewsPage() {
  const { get, set } = useFilters();
  const { client, location } = useScope();
  const { clientName, clients } = useSession();
  const place = usePlaceName();
  const decision = get("decision") ?? "";
  const replied = get("replied");
  const selected = get("review");
  const offset = Number(get("from")) || 0;
  const { data, error, refetch } = useReviews({ client_id: client, location_id: location, decision, replied, limit: SIZE, offset });
  const all = Object.values(data?.counts ?? {}).reduce((sum, number) => sum + number, 0);
  const reviews = data?.reviews ?? [];
  const narrow = (changes: Record<string, string | null>) => set({ ...changes, review: null, from: null });
  const select = useCallback((id: string | null) => set({ review: id }), [set]);
  const move = useSteps(
    reviews.map((review) => review.review_id),
    selected,
    select,
  );
  const filtered = Boolean(decision || replied || location);
  const named = !client && clients.length > 1;

  return (
    <>
      <PageHeader title="Reviews" about="What customers wrote, how urgent each review is, and the reply we propose." place={place}>
        <Download file="review_replies.csv" client={client}>
          Download replies
        </Download>
        <Download file="weekly_summary.csv" client={client}>
          Download weekly summary
        </Download>
      </PageHeader>
      <div className={selected ? "hidden xl:block" : ""}>
        <Tabs
          label="Decision"
          value={decision}
          choices={[
            { key: "", label: "All", count: data && all },
            ...DECISIONS.map(({ key, tone }) => ({ key, tone, label: laneOf(key).label, count: data && (data.counts[key] ?? 0) })),
          ]}
          onChange={(key) => narrow({ decision: key || null })}
        />
        <FilterBar>
          <FilterSelect label="Replied" value={replied ?? ""} onChange={(event) => narrow({ replied: event.target.value || null })}>
            <option value="">Replied or not</option>
            <option value="false">Not replied yet</option>
            <option value="true">Already replied</option>
          </FilterSelect>
          <LocationFilter onChange={(id) => narrow({ location: id })} />
          {filtered && (
            <Button look="ghost" onClick={() => narrow({ decision: null, replied: null, location: null })}>
              Clear filters
            </Button>
          )}
        </FilterBar>
      </div>

      {error && <ErrorState error={error} retry={() => void refetch()} />}
      {!data && !error && <Skeleton rows={8} />}
      {data && reviews.length === 0 && !selected && (
        <EmptyState
          title={filtered ? "Nothing matches these filters" : "No reviews analysed yet"}
          icon="review"
          action={filtered ? undefined : <RunChecks />}
        >
          {filtered ? "Clear a filter to see more." : "They appear after a run that includes reviews."}
        </EmptyState>
      )}
      {(reviews.length > 0 || selected) && (
        <Split
          selected={selected}
          list={
            <ListPanel
              label="Inbox"
              bottom={
                <Pagination
                  offset={offset}
                  size={SIZE}
                  total={data?.total ?? 0}
                  noun={data?.total === 1 ? "review" : "reviews"}
                  onChange={(from) => set({ from: from ? String(from) : null, review: null })}
                />
              }
            >
              {reviews.map((review) => (
                <ListRow key={review.review_id} id={review.review_id} open={review.review_id === selected} onOpen={() => select(review.review_id)}>
                  <span className="flex items-center justify-between gap-2">
                    <Stars rating={review.rating} />
                    <span className="text-meta text-muted">{showDate(review.posted_at)}</span>
                  </span>
                  <span className="block truncate text-meta text-muted">
                    {area(review.location_name)}
                    {named && `, ${clientName(review.client_id)}`}
                  </span>
                  <span className="mt-1 line-clamp-2">
                    {review.text || <span className="text-muted">Rating only, no text</span>}
                  </span>
                  <span className="mt-1.5 flex flex-wrap gap-1.5">
                    <LaneBadge lane={review.decision} />
                    <ReplyBadge review={review} />
                  </span>
                </ListRow>
              ))}
            </ListPanel>
          }
          detail={
            <ReviewDetail
              key={selected}
              id={selected!}
              client={client}
              onNext={() => move(1)}
              onPrevious={() => move(-1)}
              onClose={() => select(null)}
            />
          }
          empty={
            <EmptyState title="Choose a review to see why it was sorted this way" icon="review">
              <KeyHint />
            </EmptyState>
          }
        />
      )}
    </>
  );
}

/** Where the reply stands. The list knows no check, so an open reply only says that it waits. */
export function ReplyBadge({ review }: { review: Schemas["ReviewOut"] }) {
  const status = review.work_item_status;
  if (status === "ESCALATED" && review.decision === "escalate_now") return null; // the lane says it already
  if (status === "PENDING_REVIEW") return <Badge look="outline">Reply waiting</Badge>;
  if (status) return <StateBadge of={{ status }} />;
  return review.replied ? <Badge look="outline">Already replied</Badge> : null;
}
