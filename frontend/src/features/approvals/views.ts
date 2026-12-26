import type { Tone } from "@/components/ui";
import type { ItemSummary } from "@/lib/api";
import { OPEN } from "@/lib/status";

type View = { key: string; label: string; status: string[]; problems?: true; tone?: Tone };

const EVERY = [
  ...OPEN,
  "APPROVED",
  "REJECTED",
  "PUBLISHING",
  "PUBLISHED",
  "PUBLISH_FAILED",
  "PUBLISHED_SIMULATED",
  "SUPERSEDED",
];

/** Where a proposal can be on its way from a draft to Google. The first is the work of the day. */
export const VIEWS: View[] = [
  { key: "", label: "Waiting", status: OPEN },
  { key: "escalated", label: "Escalated", status: ["ESCALATED"], tone: "danger" },
  { key: "fixing", label: "Needs fixing", status: ["PENDING_REVIEW"], problems: true, tone: "warning" },
  { key: "questions", label: "Questions", status: ["CLARIFICATION"], tone: "warning" },
  { key: "approved", label: "Approved", status: ["APPROVED"], tone: "info" },
  { key: "publishing", label: "Publishing", status: ["PUBLISHING", "PUBLISH_FAILED"] },
  { key: "done", label: "Published", status: ["PUBLISHED", "PUBLISHED_SIMULATED"] },
  { key: "rejected", label: "Rejected", status: ["REJECTED"] },
  { key: "all", label: "All", status: EVERY },
];

/** Addresses from before the views named one status. They still work. */
const OLD: Record<string, string> = {
  PENDING_REVIEW: "",
  CLARIFICATION: "questions",
  ESCALATED: "escalated",
  APPROVED: "approved",
  REJECTED: "rejected",
  PUBLISHING: "publishing",
  PUBLISH_FAILED: "publishing",
  PUBLISHED: "done",
  PUBLISHED_SIMULATED: "done",
  SUPERSEDED: "all",
};

export const viewOf = (view: string | null, oldStatus: string | null): View =>
  VIEWS.find((one) => one.key === (view ?? OLD[oldStatus ?? ""] ?? "")) ?? VIEWS[0]!;

export const TYPE_CHOICES = [
  { key: "", label: "Everything" },
  { key: "replies", label: "Replies" },
  { key: "posts", label: "Posts" },
  { key: "fixes", label: "Listing fixes" },
];
export const TYPE_FILTERS: Record<string, string[]> = {
  replies: ["review_reply"],
  posts: ["post", "hours_post"],
  fixes: ["listing_fix"],
};
export const LANE_CHOICES: Record<string, string[]> = {
  replies: ["escalate_now", "flag_fake", "needs_human", "auto_approve"],
  posts: ["confirm", "ready"],
  fixes: ["high", "medium", "low"],
};

/** Only the API decides what can be approved together (`bulk_ok`). This puts its reasons into words, in its order. */
function whyAlone(item: ItemSummary): string {
  if (item.status === "ESCALATED") return "escalated, so an admin decides each one";
  if (item.status === "CLARIFICATION") return "waiting for an answer to a question";
  if (item.check !== "passed") return "did not pass every check";
  if (item.outdated) return "the rules changed after the check";
  if (item.type === "listing_fix") return "listing fixes, which are approved one at a time";
  if (item.type === "review_reply" && item.lane !== "auto_approve") return "reviews that a person has to judge";
  return "the client has to confirm something first";
}

export function reasonsAlone(items: ItemSummary[]): [string, number][] {
  const found = new Map<string, number>();
  for (const item of items) if (!item.bulk_ok) found.set(whyAlone(item), (found.get(whyAlone(item)) ?? 0) + 1);
  return [...found].sort((a, b) => b[1] - a[1]);
}
