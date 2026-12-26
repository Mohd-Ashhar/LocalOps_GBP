"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { CheckBadge, LaneBadge, StateBadge } from "@/components/status";
import { Drawer, ErrorState, Skeleton } from "@/components/ui";
import { HowDecided, ReviewEvidence } from "@/features/reviews/evidence";
import { api, query, type Schemas } from "@/lib/api";

/** Everything behind one decision, also for reviews that already have a reply. */
export function ReviewPanel({ id, client, onClose }: { id: string | null; client: string | null; onClose: () => void }) {
  const { data, error } = useQuery({
    queryKey: ["reviews", "one", id],
    queryFn: () => api.get<Schemas["ReviewDetail"]>(`/reviews/${encodeURIComponent(id ?? "")}`),
    enabled: id !== null,
  });
  return (
    <Drawer open={id !== null} title={data ? data.location_name : "Review"} onClose={onClose}>
      {error && <ErrorState error={error} />}
      {!data && !error && <Skeleton />}
      {data && (
        <div className="grid gap-6">
          <section aria-label="Decision">
            <p className="mb-3">
              <LaneBadge lane={data.decision} />
            </p>
            <ReviewEvidence of={data} />
          </section>
          <section aria-labelledby="how">
            <h3 id="how" className="mb-2 text-section font-semibold">
              How this was decided
            </h3>
            <HowDecided of={data} />
          </section>
          <section aria-labelledby="reply">
            <h3 id="reply" className="mb-2 text-section font-semibold">
              Reply
            </h3>
            {data.reply && data.work_item_id ? (
              <>
                <p className="mb-2 flex flex-wrap gap-2">
                  <StateBadge of={{ status: data.work_item_status ?? "" }} />
                  <CheckBadge of={data.reply} />
                </p>
                <p className="max-w-prose">{data.reply.text || "No draft yet"}</p>
                {data.reply.problems.map((problem) => (
                  <p key={problem.message} className="text-muted">
                    {problem.message}
                  </p>
                ))}
                <Link
                  href={`/approvals${query({ client, type: "replies", item: data.work_item_id })}`}
                  className="mt-2 inline-block link"
                >
                  Open it in the approval queue
                </Link>
              </>
            ) : (
              <p className="text-muted">{data.replied ? "The client had already replied." : "No reply was proposed."}</p>
            )}
          </section>
        </div>
      )}
    </Drawer>
  );
}
