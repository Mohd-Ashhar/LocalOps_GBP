"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Stars } from "@/components/facts";
import { LaneBadge, StateBadge } from "@/components/status";
import { ButtonLink, EmptyState, ErrorState, Section, Skeleton } from "@/components/ui";
import { labelOf, today } from "@/features/content";
import { countOf, issueName, neverAudited, SEVERITIES } from "@/features/listings/audit";
import { DECISIONS, ReplyBadge, useReviews } from "@/features/reviews";
import { query } from "@/lib/api";
import { area, count, showDate, showWeekday } from "@/lib/format";
import { locationHref } from "@/lib/navigation";
import { useContent, useListings } from "@/lib/queries";
import { laneOf } from "@/lib/status";

const FEW = 5;

/** Counts in a row, each a link to exactly what it counts. */
const Tiles = ({ of }: { of: { name: string; value: number; href: string }[] }) => (
  <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-[repeat(auto-fit,minmax(9rem,1fr))]">
    {of.map((one) => (
      <div key={one.name} className="relative bg-surface px-4 py-3 transition-colors hover:bg-subtle">
        <dt className="font-medium">
          <Link href={one.href} className="after:absolute after:inset-0">
            {one.name}
          </Link>
        </dt>
        <dd className="text-figure font-semibold tabular-nums">{one.value}</dd>
      </div>
    ))}
  </dl>
);

const Rows = ({ children }: { children: ReactNode }) => (
  <ul className="divide-y divide-line rounded-lg border border-line bg-surface">{children}</ul>
);

export function ListingSummary({ client }: { client: string }) {
  const { data, error, refetch } = useListings(client);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  const rows = data.listings;
  if (rows.length === 0 || neverAudited(rows).has(client))
    return (
      <EmptyState title="Not audited yet" icon="listing">
        Run the listing audit to compare this client&apos;s Google listings with its official details.
      </EmptyState>
    );
  const worst = rows.filter((row) => row.findings.length).sort((a, b) => (a.score ?? -1) - (b.score ?? -1));
  return (
    <>
      <Tiles
        of={SEVERITIES.map((key) => ({
          name: `${laneOf(key).label} severity`,
          value: countOf(rows, key),
          href: `/listings${query({ client, severity: key })}`,
        }))}
      />
      <Section
        title="Listings to look at first"
        about="The lowest scores first. The score is our own measure of how complete and correct a listing is."
        aside={<ButtonLink href={`/listings${query({ client })}`}>Open the audit</ButtonLink>}
      >
        {worst.length === 0 && <p className="text-success">No issues on any listing.</p>}
        {worst.length > 0 && (
          <Rows>
            {worst.slice(0, FEW).map((row) => (
              <li key={row.location_id + row.listing_id} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
                <span>
                  <Link href={locationHref(client, row.location_id)} className="font-medium underline-offset-3 hover:underline">
                    {area(row.location_name)}
                  </Link>
                  <span className="block text-muted">{row.findings.map((one) => issueName(one.issue_type)).join(", ")}</span>
                </span>
                <span className="shrink-0 text-muted tabular-nums">{row.score === null ? "No score" : `${row.score} of 100`}</span>
              </li>
            ))}
          </Rows>
        )}
      </Section>
    </>
  );
}

export function ReviewSummary({ client }: { client: string }) {
  const { data, error, refetch } = useReviews({ client_id: client, replied: "false", limit: FEW });
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  if (data.total === 0)
    return (
      <EmptyState title="No reviews without a reply" icon="review" action={<ButtonLink href={`/reviews${query({ client })}`}>Open all reviews</ButtonLink>}>
        New reviews appear after a run that includes reviews.
      </EmptyState>
    );
  return (
    <>
      <Tiles
        of={DECISIONS.map(({ key }) => ({
          name: laneOf(key).label,
          value: data.counts[key] ?? 0,
          href: `/reviews${query({ client, decision: key, replied: "false" })}`,
        }))}
      />
      <Section
        title="Newest reviews without a reply"
        aside={<ButtonLink href={`/reviews${query({ client })}`}>Open all reviews</ButtonLink>}
      >
        <Rows>
          {data.reviews.map((review) => (
            <li key={review.review_id} className="px-4 py-2.5">
              <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Stars rating={review.rating} />
                <span className="text-muted">
                  {area(review.location_name)}, {showDate(review.posted_at)}
                </span>
                <LaneBadge lane={review.decision} />
                <ReplyBadge review={review} />
              </p>
              <Link href={`/reviews${query({ client, review: review.review_id })}`} className="mt-1 line-clamp-2 underline-offset-3 hover:underline">
                {review.text || "Rating only, no text"}
              </Link>
            </li>
          ))}
        </Rows>
      </Section>
    </>
  );
}

export function ContentSummary({ client }: { client: string }) {
  const { data, error, refetch } = useContent(client);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  const coming = data.posts.filter((post) => post.post_date >= today());
  const states = [...new Set(coming.map(labelOf))].sort();
  if (coming.length === 0)
    return (
      <EmptyState title="No posts planned from today" icon="calendar" action={<ButtonLink href={`/content${query({ client })}`}>Open the calendar</ButtonLink>}>
        {count(data.offers.length, "offer")} on file. A run that includes content plans four weeks of posts from them.
      </EmptyState>
    );
  return (
    <>
      <Tiles
        of={states.map((label) => ({
          name: label,
          value: coming.filter((post) => labelOf(post) === label).length,
          href: `/content${query({ client, state: label, show: "list" })}`,
        }))}
      />
      <Section
        title="Next posts"
        about={`${count(coming.length, "post")} planned from today, from ${count(data.offers.length, "offer")}.`}
        aside={<ButtonLink href={`/content${query({ client })}`}>Open the calendar</ButtonLink>}
      >
        <Rows>
          {coming.slice(0, FEW).map((post) => (
            <li key={post.work_item_id} className="px-4 py-2.5">
              <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="text-muted">{showWeekday(post.post_date)}</span>
                <Link href={`/content${query({ client, post: post.work_item_id })}`} className="font-medium underline-offset-3 hover:underline">
                  {post.offer_title}, {area(post.location_name)}
                </Link>
                <StateBadge of={{ ...post, due: post.post_date }} />
              </p>
              <p className="mt-0.5 line-clamp-2">{post.text || "No draft yet"}</p>
            </li>
          ))}
        </Rows>
      </Section>
    </>
  );
}
