"use client";

import Link from "next/link";

import { Facts, Stars } from "@/components/facts";
import { PageHeader } from "@/components/page-header";
import { LaneBadge, StateBadge } from "@/components/status";
import { Badge, ButtonLink, EmptyState, ErrorState, Section, Skeleton } from "@/components/ui";
import { Rating, type Weekly } from "@/features/clients/ratings";
import { today } from "@/features/content";
import { Performance } from "@/features/google/figures";
import { useFixes } from "@/features/listings";
import { neverAudited, type Formula } from "@/features/listings/audit";
import { ByHand, ListingDetail } from "@/features/listings/detail";
import { ReplyBadge, useReviews } from "@/features/reviews";
import { query } from "@/lib/api";
import { area, count, plain, showDate, showWeekday } from "@/lib/format";
import { clientHref } from "@/lib/navigation";
import { useClient, useContent, useGoogleStates, useListings, useWorkItems } from "@/lib/queries";
import { useScope } from "@/lib/session";
import { OPEN, sumOf } from "@/lib/status";

import { googleOf } from ".";

const FEW = 5;

/** One place with everything we know about it. */
export function LocationPage() {
  const { client: clientId, location } = useScope();
  const client = clientId ?? "";
  const { data, error, refetch } = useClient(clientId);
  const audit = useListings(clientId);
  const fixes = useFixes(clientId);
  const waiting = useWorkItems({ client_id: clientId, location_id: location, limit: 1 });
  const reviews = useReviews({ client_id: clientId, location_id: location, limit: FEW });
  const content = useContent(clientId);
  const google = useGoogleStates(clientId)[0];
  if (error)
    return (
      <>
        <PageHeader title="This location cannot be shown" trail={[["Clients", "/clients"]]} />
        <ErrorState error={error} retry={() => void refetch()} />
      </>
    );
  if (!data) return <Skeleton rows={8} />;
  const place = data.locations.find((one) => one.location_id === location);
  const trail: [string, string][] = [
    ["Clients", "/clients"],
    [data.client_name, clientHref(client)],
    ["Locations", clientHref(client, "locations")],
  ];
  if (!place)
    return (
      <>
        <PageHeader title="Location not found" trail={trail} />
        <EmptyState title={`${data.client_name} has no location with this address`} icon="location">
          It may have been removed from the client&apos;s data.
        </EmptyState>
      </>
    );

  const week = place.summary as Weekly | null;
  const listings = audit.data?.listings.filter((one) => one.location_id === location) ?? [];
  const audited = !neverAudited(audit.data?.listings ?? []).has(client);
  const posts = content.data?.posts.filter((post) => post.location_id === location && post.post_date >= today()) ?? [];
  const open = sumOf(waiting.data?.counts, OPEN);
  const profile = googleOf(google?.data, Boolean(google?.error), place.location_id);
  const themes = [1, 2, 3].flatMap((n) => (week?.[`theme_${n}`] ? [`${plain(week[`theme_${n}`]!)} (${week[`theme_${n}_count`]})`] : []));

  return (
    <>
      <PageHeader title={area(place.name)} about={place.address} trail={trail}>
        {place.status !== "open" && <Badge tone="warning">{plain(place.status)}</Badge>}
        <ButtonLink href={`/approvals${query({ client, location })}`} icon="approvals">
          {waiting.data ? (open ? `${count(open, "item")} waiting for approval` : "Nothing waiting for approval") : "Approval queue"}
        </ButtonLink>
      </PageHeader>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="panel p-5" aria-label="Official details">
          <h2 className="text-section">Official details</h2>
          <p className="text-muted">What the client told us. Listings are compared with this.</p>
          <Facts
            rows={[
              ["Phone", place.phone || "None"],
              ["Website", <span key="site" className="break-all">{place.website || "None"}</span>],
              ["Categories", place.categories.map(plain).join(", ") || "None"],
              ["Opening hours", <Hours key="hours" of={place.hours} />],
            ]}
          />
        </section>
        <section className="panel p-5" aria-label="How it is doing">
          <h2 className="text-section">How it is doing</h2>
          <p className="text-muted">The last 28 days, from the latest run that read reviews.</p>
          <Facts
            rows={[
              ["Rating", <Rating key="rating" week={week} />],
              ["Top themes", themes.join(", ") || "None yet"],
              ["Summary", week?.summary ?? "Appears after a run that includes reviews"],
              ["Google profile", profile.tone ? <Badge key="google" tone={profile.tone}>{profile.label}</Badge> : profile.label],
            ]}
          />
        </section>
      </div>

      <Section title={listings.length > 1 ? `${listings.length} Google listings` : "Google listing"}>
        {audit.error && <ErrorState error={audit.error} retry={() => void audit.refetch()} />}
        {audit.isPending && <Skeleton rows={4} />}
        {audit.data && listings.length === 0 && <EmptyState title="Not audited yet" icon="listing">Run the listing audit to compare it with the official details.</EmptyState>}
        {listings.some((one) => one.findings.length) && <ByHand />}
        <div className="grid gap-5">
          {listings.map((row) => (
            <ListingDetail
              key={row.listing_id ?? "none"}
              row={row}
              formula={audit.data!.formula as Formula}
              fixes={fixes}
              client={client}
              audited={audited}
              linked={false}
            />
          ))}
        </div>
      </Section>

      <Performance client={client} location={place.location_id} />

      <div className="mt-8 grid items-start gap-8 xl:grid-cols-2 [&>section]:mt-0">
        <Section
          title="Latest reviews"
          aside={
            <Link href={`/reviews${query({ client, location })}`} className="link">
              {reviews.data ? `All ${count(reviews.data.total, "review")}` : "All reviews"}
            </Link>
          }
        >
          {reviews.error && <ErrorState error={reviews.error} />}
          {reviews.isPending && <Skeleton rows={4} />}
          {reviews.data?.reviews.length === 0 && <EmptyState title="No reviews analysed yet" icon="review" />}
          {reviews.data && reviews.data.reviews.length > 0 && (
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
              {reviews.data.reviews.map((review) => (
                <li key={review.review_id} className="px-4 py-2.5">
                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <Stars rating={review.rating} />
                    <span className="text-muted">{showDate(review.posted_at)}</span>
                    <LaneBadge lane={review.decision} />
                    <ReplyBadge review={review} />
                  </p>
                  <Link
                    href={`/reviews${query({ client, location, review: review.review_id })}`}
                    className="mt-1 line-clamp-2 underline-offset-3 hover:underline"
                  >
                    {review.text || "Rating only, no text"}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Section>
        <Section
          title="Next posts"
          aside={
            <Link href={`/content${query({ client, location })}`} className="link">
              Open in the calendar
            </Link>
          }
        >
          {content.error && <ErrorState error={content.error} />}
          {content.isPending && <Skeleton rows={4} />}
          {content.data && posts.length === 0 && <EmptyState title="No posts planned from today" icon="calendar" />}
          {posts.length > 0 && (
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
              {posts.slice(0, FEW).map((post) => (
                <li key={post.work_item_id} className="px-4 py-2.5">
                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="text-muted">{showWeekday(post.post_date)}</span>
                    <Link
                      href={`/content${query({ client, location, post: post.work_item_id })}`}
                      className="font-medium underline-offset-3 hover:underline"
                    >
                      {post.offer_title}
                    </Link>
                    <StateBadge of={{ ...post, due: post.post_date }} />
                  </p>
                  <p className="mt-0.5 line-clamp-2">{post.text || "No draft yet"}</p>
                </li>
              ))}
              {posts.length > FEW && <li className="px-4 py-2.5 text-muted">And {posts.length - FEW} more.</li>}
            </ul>
          )}
        </Section>
      </div>
    </>
  );
}

const WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const byWeekday = ([a]: [string, string], [b]: [string, string]) => WEEK.indexOf(a.slice(0, 3).toLowerCase()) - WEEK.indexOf(b.slice(0, 3).toLowerCase());

const Hours = ({ of }: { of: Record<string, string> }) =>
  Object.keys(of).length === 0 ? (
    "None"
  ) : (
    <span className="grid grid-cols-[max-content_1fr] gap-x-3">
      {Object.entries(of).sort(byWeekday).map(([day, hours]) => (
        <span key={day} className="contents">
          <span className="text-muted">{plain(day)}</span>
          <span className="tabular-nums">{hours}</span>
        </span>
      ))}
    </span>
  );
