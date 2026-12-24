"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { HowDecided, ReviewEvidence } from "@/components/review-evidence";
import { CheckTag, Failed, LaneTag, Loading, SidePanel, StatusTag } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";

/** Everything behind one decision, also for reviews that already have a reply. */
export function ReviewPanel({ id, client, onClose }: { id: string | null; client: string | null; onClose: () => void }) {
  const { data, error } = useQuery({
    queryKey: ["reviews", "one", id],
    queryFn: () => api.get<Schemas["ReviewDetail"]>(`/reviews/${encodeURIComponent(id ?? "")}`),
    enabled: id !== null,
  });
  return (
    <SidePanel open={id !== null} title={data ? data.location_name : "Review"} onClose={onClose}>
      {error && <Failed error={error} />}
      {!data && !error && <Loading />}
      {data && (
        <div className="grid gap-6">
          <section aria-label="Decision">
            <p className="mb-3">
              <LaneTag lane={data.decision} />
            </p>
            <ReviewEvidence of={data} />
          </section>
          <section aria-labelledby="how">
            <h3 id="how" className="mb-2 text-lg font-semibold">
              How this was decided
            </h3>
            <HowDecided of={data} />
          </section>
          <section aria-labelledby="reply">
            <h3 id="reply" className="mb-2 text-lg font-semibold">
              Reply
            </h3>
            {data.reply && data.work_item_id ? (
              <>
                <p className="mb-2 flex flex-wrap gap-2">
                  <StatusTag status={data.work_item_status ?? ""} />
                  <CheckTag check={data.reply.check} />
                </p>
                <p className="max-w-prose">{data.reply.text || "No draft yet"}</p>
                {data.reply.problems.map((problem) => (
                  <p key={problem.message} className="text-quiet">
                    {problem.message}
                  </p>
                ))}
                <Link
                  href={`/approvals${query({ client, type: "replies", item: data.work_item_id })}`}
                  className="mt-2 inline-block text-rind underline underline-offset-3"
                >
                  Open it in Approvals
                </Link>
              </>
            ) : (
              <p className="text-quiet">{data.replied ? "The client had already replied." : "No reply was proposed."}</p>
            )}
          </section>
        </div>
      )}
    </SidePanel>
  );
}
