import { Facts } from "@/components/facts";
import { HowDecided, ReviewEvidence, type Decided } from "@/components/review-evidence";
import type { ItemDetail } from "@/lib/api";
import { capital, plain, showDate } from "@/lib/format";

type FixContext = {
  issue_type: string;
  evidence: Record<string, unknown>;
  current_value: string;
  correct_value: string;
  listing_id: string | null;
  method: string;
};

type PostContext = {
  offer: { title: string; terms: string; start_date: string; end_date: string; allowed_days: string[] };
  angle: string;
  week: number;
};

export function Evidence({ detail }: { detail: ItemDetail }) {
  if (typeof detail.context.cleared_at === "string") return <Cleared on={detail.context.cleared_at} />;
  if (detail.item.type === "listing_fix") return <FixEvidence of={detail.context as FixContext} />;
  if (detail.item.type !== "review_reply") return <PostEvidence of={detail.context as PostContext} />;
  const review = detail.context as Decided;
  return (
    <>
      <ReviewEvidence of={review} />
      <details className="mt-5 border-t border-line pt-3">
        <summary className="font-semibold">How this was decided</summary>
        <div className="mt-3">
          <HowDecided of={review} />
        </div>
      </details>
    </>
  );
}

function Cleared({ on }: { on: string }) {
  return (
    <p className="max-w-prose">
      Our copy of what Google showed was deleted on {showDate(on)}. Google lets us keep it for 30 days, unless it is read
      again. The texts, the decisions and the history of this item are still here.
    </p>
  );
}

const PROOF: Record<string, string> = {
  official_name: "Client record, name",
  official_address: "Client record, address",
  official_status: "Client record, status",
  signs_of_activity: "Still active because",
  agreeing: "Same as the main listing",
  disagreeing: "Not the same",
  primary: "Listing to keep",
  other_faults: "Other faults on this copy",
  reviews_to_keep: "Reviews on this copy",
  photo_count: "Photos",
  last_photo_date: "Last photo",
  changed_by_google: "Changed by Google itself",
};

/** The facts a finding rests on, as the audit saved them. */
export function proofOf(evidence: Record<string, unknown>): [string, string][] {
  return Object.entries(evidence)
    .filter(([name]) => !["verdict", "reason"].includes(name)) // "How we know" already says both
    .filter(([, value]) => value !== null && String(value) !== "")
    .map(([name, value]) => [PROOF[name] ?? plain(name), sayValue(name, value)]);
}

function sayValue(name: string, value: unknown): string {
  if (name.endsWith("_date")) return showDate(String(value));
  if (value === true) return "Yes";
  return capital(Array.isArray(value) ? value.join("; ") : String(value));
}

function FixEvidence({ of }: { of: FixContext }) {
  return (
    <>
      <div className="grid gap-3">
        <div>
          <p className="text-quiet">On Google now</p>
          <p className="text-lg">
            <mark className="marked">{of.current_value}</mark>
          </p>
        </div>
        <div>
          <p className="text-quiet">{/_mismatch$|_holiday_hours$/.test(of.issue_type) ? "Client record" : "What it needs"}</p>
          <p className="text-lg">{of.correct_value}</p>
        </div>
      </div>
      <Facts
        rows={[
          ["How we know", of.method],
          ["Listing", of.listing_id ?? "None found"],
          ...proofOf(of.evidence ?? {}),
        ]}
      />
    </>
  );
}

function PostEvidence({ of }: { of: PostContext }) {
  const { offer } = of;
  const days = offer.allowed_days.length === 7 ? "Every day" : offer.allowed_days.map((day) => plain(day)).join(", ");
  return (
    <>
      <p className="font-semibold">{offer.title}</p>
      <blockquote className="mt-1 text-lg leading-relaxed">
        <mark className="marked">{offer.terms}</mark>
      </blockquote>
      <Facts
        rows={[
          [
            "Runs",
            offer.start_date === offer.end_date
              ? showDate(offer.start_date)
              : `${showDate(offer.start_date)} to ${showDate(offer.end_date)}`,
          ],
          ["Days", days],
          ["Week", `${of.week} of 4`],
          ["Focus", of.angle],
        ]}
      />
    </>
  );
}
