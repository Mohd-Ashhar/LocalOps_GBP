"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Download } from "@/components/download";
import { Stars } from "@/components/facts";
import { PageHeader } from "@/components/page-header";
import { LaneBadge } from "@/components/status";
import { Button, EmptyState, ErrorState, Skeleton, TableBox, Tabs } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { plain, showDate } from "@/lib/format";
import { useFilters } from "@/lib/session";
import { laneOf, stateOf } from "@/lib/status";

import { ReviewPanel } from "./panel";

const DECISIONS = ["escalate_now", "flag_fake", "needs_human", "auto_approve"];
const PAGE = 50;

export function ReviewsPage() {
  const { get, set } = useFilters();
  const client = get("client");
  const decision = get("decision") ?? "";
  const replied = get("replied");
  const offset = Number(get("from") ?? 0);
  const filters = { client_id: client, location_id: get("location"), decision, replied, limit: PAGE, offset };
  const { data, error, refetch } = useQuery({
    queryKey: ["reviews", filters],
    queryFn: () => api.get<Schemas["ReviewsPage"]>(`/reviews${query(filters)}`),
    placeholderData: (previous) => previous,
  });
  const all = Object.values(data?.counts ?? {}).reduce((sum, number) => sum + number, 0);

  return (
    <>
      <PageHeader title="Reviews">
        <select
          aria-label="Replied"
          value={replied ?? ""}
          onChange={(event) => set({ replied: event.target.value || null, from: null })}
          className="field"
        >
          <option value="">Replied or not</option>
          <option value="false">Not replied yet</option>
          <option value="true">Already replied</option>
        </select>
        <Download file="review_replies.csv" client={client}>
          Download replies
        </Download>
        <Download file="weekly_summary.csv" client={client}>
          Download weekly summary
        </Download>
      </PageHeader>
      <Tabs
        label="Decision"
        value={decision}
        choices={[
          { key: "", label: `All ${all}` },
          ...DECISIONS.map((key) => ({ key, label: `${laneOf(key).label} ${data?.counts[key] ?? 0}` })),
        ]}
        onChange={(key) => set({ decision: key || null, from: null })}
      />
      {error && <ErrorState error={error} retry={() => void refetch()} />}
      {!data && !error && <Skeleton />}
      {data?.reviews.length === 0 && (
        <EmptyState title={all ? "Nothing matches these filters" : "No reviews analysed yet"}>
          {all ? "Clear a filter to see more." : "They appear after a run that includes reviews."}
        </EmptyState>
      )}
      {data && data.reviews.length > 0 && (
        <>
          <TableBox>
            <table className="grid-table min-w-220">
              <thead>
                <tr>
                  <th className="w-[38%]">Review</th>
                  <th>Location</th>
                  <th>Decision</th>
                  <th className="w-[26%]">Why</th>
                  <th>Reply</th>
                </tr>
              </thead>
              <tbody>
                {data.reviews.map((review) => (
                  <tr key={review.review_id}>
                    <td>
                      <Stars rating={review.rating} />
                      <span className="ml-2 text-muted">{showDate(review.posted_at)}</span>
                      <p className="mt-0.5">{review.text || <span className="text-muted">Rating only, no text</span>}</p>
                    </td>
                    <td>{review.location_name}</td>
                    <td>
                      <LaneBadge lane={review.decision} />
                      <span className="mt-1 block text-muted">{plain(review.theme)}</span>
                    </td>
                    <td>
                      {review.reason}
                      <Button look="link" className="block py-0!" onClick={() => set({ review: review.review_id })}>
                        See the evidence
                      </Button>
                    </td>
                    <td>
                      {review.work_item_id ? (
                        <Link
                          href={`/approvals${query({ client, type: "replies", item: review.work_item_id })}`}
                          className="link"
                        >
                          {review.work_item_status ? stateOf({ status: review.work_item_status }).label : "Open"}
                        </Link>
                      ) : (
                        <span className="text-muted">{review.replied ? "Replied before" : "None"}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
          <div className="mt-4 flex items-center gap-3">
            <Button disabled={offset === 0} onClick={() => set({ from: String(Math.max(0, offset - PAGE)) })}>
              Newer
            </Button>
            <Button disabled={offset + PAGE >= data.total} onClick={() => set({ from: String(offset + PAGE) })}>
              Older
            </Button>
            <span className="text-muted">
              {offset + 1} to {Math.min(offset + PAGE, data.total)} of {data.total}
            </span>
          </div>
        </>
      )}
      <ReviewPanel id={get("review")} client={client} onClose={() => set({ review: null })} />
    </>
  );
}
