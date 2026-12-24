import { Fragment, type ReactNode } from "react";

import type { ItemDetail } from "@/lib/api";
import { plain, showDate } from "@/lib/format";

/** Finds each phrase in the text, ignoring case and spacing, and joins overlapping ranges. */
export function findRanges(text: string, phrases: string[]): [number, number][] {
  const found: [number, number][] = [];
  for (const phrase of phrases) {
    const words = phrase.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const pattern = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
    const match = new RegExp(pattern, "i").exec(text);
    if (match) found.push([match.index, match.index + match[0].length]);
  }
  found.sort((a, b) => a[0] - b[0]);
  const joined: [number, number][] = [];
  for (const [start, end] of found) {
    const last = joined.at(-1);
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else joined.push([start, end]);
  }
  return joined;
}

export function Highlighted({ text, phrases }: { text: string; phrases: string[] }) {
  const parts: ReactNode[] = [];
  let at = 0;
  for (const [start, end] of findRanges(text, phrases)) {
    parts.push(<Fragment key={at}>{text.slice(at, start)}</Fragment>);
    parts.push(
      <mark key={`m${start}`} className="marked">
        {text.slice(start, end)}
      </mark>,
    );
    at = end;
  }
  return (
    <>
      {parts}
      {text.slice(at)}
    </>
  );
}

export const Stars = ({ rating }: { rating: number }) => (
  <span role="img" aria-label={`${rating} out of 5 stars`} className="tracking-wider whitespace-nowrap">
    <span className="text-ink">{"★".repeat(rating)}</span>
    <span className="text-line">{"★".repeat(5 - rating)}</span>
  </span>
);

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="mt-4 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1.5">
      {rows.map(([name, value]) => (
        <Fragment key={name}>
          <dt className="text-quiet">{name}</dt>
          <dd>{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

const DECIDED_BY: Record<string, string> = {
  rules: "Code rules, without AI",
  first_reading: "First AI reading",
  second_opinion: "A stronger model, as a second opinion",
  failure: "The AI could not read it, so a person decides",
};

type ReviewContext = {
  rating: number;
  text: string;
  author: string;
  posted_at: string;
  reason: string;
  theme: string;
  decided_by: string;
  evidence: { quote: string }[];
  signals: { matched: string }[];
};

type FixContext = {
  issue_type: string;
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
  if (detail.item.type === "review_reply") return <ReviewEvidence of={detail.context as ReviewContext} />;
  if (detail.item.type === "listing_fix") return <FixEvidence of={detail.context as FixContext} />;
  return <PostEvidence of={detail.context as PostContext} />;
}

function ReviewEvidence({ of }: { of: ReviewContext }) {
  const phrases = [...of.evidence.map((item) => item.quote), ...of.signals.map((item) => item.matched)];
  return (
    <>
      <p className="flex flex-wrap items-baseline gap-x-3 text-quiet">
        <Stars rating={of.rating} />
        {of.author}, {showDate(of.posted_at)}
      </p>
      <blockquote className="mt-2 text-lg leading-relaxed">
        {of.text ? (
          <Highlighted text={of.text} phrases={phrases} />
        ) : (
          <span className="text-quiet">Rating only, no text</span>
        )}
      </blockquote>
      <Facts
        rows={[
          ["Why", of.reason],
          ["Theme", plain(of.theme)],
          ["Decided by", DECIDED_BY[of.decided_by] ?? of.decided_by],
        ]}
      />
    </>
  );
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
