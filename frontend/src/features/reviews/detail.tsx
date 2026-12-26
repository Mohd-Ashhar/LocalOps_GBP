"use client";

import { useQuery } from "@tanstack/react-query";

import { LaneBadge } from "@/components/status";
import { Banner, ErrorState, IconButton, Skeleton } from "@/components/ui";
import { WorkItem } from "@/features/work-item";
import { api, query, type Schemas } from "@/lib/api";

import { HowDecided, ReviewEvidence } from "./evidence";

type Steps = { onNext: () => void; onPrevious: () => void; onClose: () => void };

/** With a proposed reply it is the same item as in the approval queue, with the same actions. Without one, it still
 *  explains the decision. */
export function ReviewDetail({ id, client, ...steps }: { id: string; client: string | null } & Steps) {
  const { data, error, refetch } = useQuery({
    queryKey: ["reviews", "one", id],
    queryFn: () => api.get<Schemas["ReviewDetail"]>(`/reviews/${encodeURIComponent(id)}`),
  });
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <div className="panel"><Skeleton kind="text" rows={9} /></div>;
  if (data.work_item_id)
    return (
      <WorkItem
        id={data.work_item_id}
        queueHref={`/approvals${query({ client, type: "replies", view: "all", item: data.work_item_id })}`}
        {...steps}
      />
    );
  return (
    <article className="rounded-lg border border-line bg-surface" aria-labelledby="review-title">
      <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <div className="mb-1.5">
            <LaneBadge lane={data.decision} />
          </div>
          <h2 id="review-title" className="text-section">
            {data.rating}-star review
          </h2>
          <p className="text-muted">{data.location_name}</p>
        </div>
        <div className="flex shrink-0 gap-0.5">
          <IconButton icon="up" label="Previous review" onClick={steps.onPrevious} />
          <IconButton icon="down" label="Next review" onClick={steps.onNext} />
          <IconButton icon="close" label="Back to the list" onClick={steps.onClose} />
        </div>
      </header>
      <div className="border-b border-line px-5 py-3">
        <Banner>{data.replied ? "The client had already replied." : "No reply was proposed."}</Banner>
      </div>
      <section className="px-5 py-5" aria-label="What we found">
        <ReviewEvidence of={data} />
      </section>
      <section className="border-t border-line px-5 py-5" aria-labelledby="how">
        <h3 id="how" className="mb-3">
          How this was decided
        </h3>
        <HowDecided of={data} />
      </section>
    </article>
  );
}
