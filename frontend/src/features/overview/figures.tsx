"use client";

import Link from "next/link";

import { query, type Schemas } from "@/lib/api";
import { useContent, useGoogleStates, useListings, useWorkItems } from "@/lib/queries";
import { OPEN, sumOf } from "@/lib/status";

type Figure = { name: string; value: number | undefined; failed?: boolean; about: string; href: string; urgent?: boolean };

/** Four numbers that ask for something, and four that say how much there is. Each one leads to what it counts. */
export function KeyFigures({ client, rows }: { client: string | null; rows?: Schemas["ClientOverview"][] }) {
  const reviews = useWorkItems({ client_id: client, type: ["review_reply"], limit: 1 });
  const ready = useWorkItems({ client_id: client, status: ["PENDING_REVIEW"], has_problems: false, limit: 1 });
  const listings = useListings(client);
  const content = useContent(client);
  const google = useGoogleStates(client);
  const to = (page: string, more = {}) => `/${page}${query({ client, ...more })}`;
  const sum = (field: "escalated" | "locations") => rows?.reduce((total, row) => total + row[field], 0);

  const faulty = listings.data && new Set(listings.data.listings.filter((one) => one.findings.length).map((one) => one.client_id + one.location_id)).size;
  const today = new Date().toLocaleDateString("en-CA");
  const planned = content.data?.posts.filter((post) => post.post_date >= today && !["REJECTED", "SUPERSEDED"].includes(post.status));
  const agreed = planned?.filter((post) => !OPEN.includes(post.status)).length;

  const urgent: Figure[] = [
    { name: "Escalated", value: sum("escalated"), about: "for an admin", href: to("approvals", { view: "escalated" }), urgent: true },
    { name: "Ready to approve", value: ready.data?.total, failed: ready.isError, about: "passed every check", href: to("approvals") },
    {
      name: "Reviews waiting",
      value: reviews.data && sumOf(reviews.data.counts, OPEN),
      failed: reviews.isError,
      about: "for a decision on the reply",
      href: to("approvals", { type: "replies" }),
    },
    {
      name: "Locations with issues",
      value: faulty,
      failed: listings.isError,
      about: "in the latest listing audit",
      href: to("listings"),
    },
  ];
  return (
    <section aria-label="Key figures" className="mt-8">
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line lg:grid-cols-4">
        {urgent.map((one) => (
          <div key={one.name} className="relative bg-surface px-4 py-3 transition-colors hover:bg-subtle">
            <dt className="font-medium">
              <Link href={one.href} className="after:absolute after:inset-0">
                {one.name}
              </Link>
            </dt>
            <dd>
              <span className={`text-figure font-semibold tabular-nums ${one.urgent && one.value ? "text-danger" : ""}`}>
                {one.value ?? (one.failed ? "Not available" : <Waiting />)}
              </span>
              <span className="block text-meta text-muted">{one.about}</span>
            </dd>
          </div>
        ))}
      </dl>
      <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-1.5 px-1">
        {!client && <Quiet name="Clients" value={rows?.length} />}
        <Quiet name="Locations" value={sum("locations")} />
        <Quiet
          name="Posts planned from today"
          value={content.isError ? "not available" : planned && (planned.length ? `${planned.length}, ${agreed} approved` : 0)}
        />
        <Quiet name="Google" value={googleHealth(google.map((one) => one.data), google.some((one) => one.isError))} />
      </dl>
    </section>
  );
}

const Waiting = () => <span className="inline-block h-6 w-10 animate-pulse-soft rounded bg-line align-middle" />;

const Quiet = ({ name, value }: { name: string; value: number | string | undefined }) => (
  <div className="flex items-baseline gap-1.5">
    <dt className="text-muted">{name}</dt>
    <dd className="font-semibold tabular-nums">{value ?? <Waiting />}</dd>
  </div>
);

/** A mock never counts as a connection to Google. */
function googleHealth(states: (Schemas["GoogleOut"] | undefined)[], failed: boolean): string | undefined {
  if (failed) return "not available";
  if (states.some((one) => !one)) return undefined;
  const known = states.filter((one) => one !== undefined);
  if (known.every((one) => one.mode === "off" && !one.state)) return "switched off";
  const live = known.filter((one) => one.state === "connected" && one.connected_to === "live").length;
  const mock = known.filter((one) => one.state === "connected" && one.connected_to === "mock").length;
  const said = `${live} of ${known.length} connected`;
  return mock ? `${said}, ${mock} to a mock` : said;
}
