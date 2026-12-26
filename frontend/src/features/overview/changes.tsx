"use client";

import Link from "next/link";

import { RunBadge } from "@/components/status";
import { EmptyState, ErrorState, Section, Skeleton, TableBox } from "@/components/ui";
import type { Weekly } from "@/features/clients/ratings";
import { query, type Schemas } from "@/lib/api";
import { area, capital, count, didWhat, showTime } from "@/lib/format";
import { locationHref } from "@/lib/navigation";
import { useClientDetails, useRuns } from "@/lib/queries";
import { useSession } from "@/lib/session";

/** Per location, as the latest run saved them. No average over locations: that would hide the one that is falling. */
export function RatingChanges({ client }: { client: string | null }) {
  const { clientName } = useSession();
  const details = useClientDetails(client);
  const places = details.flatMap((one) => one.data?.locations ?? []);
  const known = places.map((place) => ({ place, week: place.summary as Weekly | null }));
  const having = (trend: string) => known.filter(({ week }) => week?.rating_trend === trend);
  const down = having("down").sort((a, b) => change(a.week!) - change(b.week!));
  const failed = details.find((one) => one.error);
  if (details.some((one) => one.isPending)) return <Section title="Rating changes"><Skeleton rows={3} /></Section>;
  const said = [
    [having("up").length, "up"],
    [down.length, "down"],
    [having("steady").length, "steady"],
    [having("not enough reviews").length, "with too few reviews to say"],
  ]
    .filter(([number]) => number)
    .map(([number, words]) => `${number} ${words}`)
    .join(", ");
  return (
    <Section
      title="Rating changes"
      about={known.some(({ week }) => week) ? `Last 28 days against the 28 before: ${said}.` : undefined}
      aside={
        <Link href={`/performance${query({ client })}`} className="link">
          All ratings
        </Link>
      }
    >
      {failed?.error && <ErrorState error={failed.error} />}
      {down.length > 0 && (
        <TableBox>
          <table className="grid-table min-w-160">
            <thead>
              <tr>
                <th>Falling</th>
                {!client && <th>Client</th>}
                <th className="num">28 days before</th>
                <th className="num">Last 28 days</th>
                <th className="num">Reviews</th>
                <th className="w-[45%]">This week</th>
              </tr>
            </thead>
            <tbody>
              {down.slice(0, 5).map(({ place, week }) => (
                <tr key={place.client_id + place.location_id}>
                  <td className="font-medium">
                    <Link
                      href={locationHref(place.client_id, place.location_id)}
                      className="underline-offset-3 hover:underline"
                    >
                      {area(place.name)}
                    </Link>
                  </td>
                  {!client && <td>{clientName(place.client_id)}</td>}
                  <td className="num">{week!.avg_rating_prior_28_days?.toFixed(1)}</td>
                  <td className="num font-semibold">{week!.avg_rating_last_28_days?.toFixed(1)}</td>
                  <td className="num">{week!.reviews_last_28_days}</td>
                  <td className="text-muted">{week!.summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      {down.length > 5 && <p className="mt-2 text-muted">And {count(down.length - 5, "more location")} falling.</p>}
      {down.length === 0 && !failed && (
        <p className="text-muted">
          {known.some(({ week }) => week) ? "No location is falling." : "Ratings appear after a run that includes reviews."}
        </p>
      )}
    </Section>
  );
}

const change = (week: Weekly) => (week.avg_rating_last_28_days ?? 0) - (week.avg_rating_prior_28_days ?? 0);

export function Decisions({ client, all }: { client: string | null; all?: Schemas["RecentDecision"][] }) {
  const { clientName, clients } = useSession();
  const shown = all?.filter((one) => !client || one.client_id === client);
  // The API returns the newest eight of all clients, so for one client this can leave some out.
  const partial = client && clients.length > 1;
  return (
    <Section
      title="Latest decisions"
      about={partial ? `Only those among the last ${all?.length ?? 8} of all your clients` : undefined}
    >
      {!shown && <Skeleton rows={4} />}
      {shown?.length === 0 && (
        <EmptyState title={partial ? "None among the latest" : "No decisions yet"}>
          {partial ? "Older decisions are in the history of each item." : "What people approve, edit and reject appears here."}
        </EmptyState>
      )}
      {shown && shown.length > 0 && (
        <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
          {shown.map((one) => (
            <li key={one.created_at + one.item_id} className="px-4 py-2.5">
              <Link
                href={`/approvals${query({ client, view: "all", item: one.item_id })}`}
                className="font-medium underline-offset-3 hover:underline"
              >
                {one.title}
              </Link>
              : {one.user} {didWhat(one)}
              {one.reason && <span className="block">&ldquo;{one.reason}&rdquo;</span>}
              <span className="block text-meta text-muted">
                <time dateTime={one.created_at}>{showTime(one.created_at)}</time>
                {!client && `, ${clientName(one.client_id)}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

const NOBODY = "No person"; // how the API names a run that the system started

export function Runs({ client }: { client: string | null }) {
  const { clientName } = useSession();
  const { data, error, refetch } = useRuns(client);
  return (
    <Section
      title="Latest runs"
      aside={
        <Link href={`/runs${query({ client })}`} className="link">
          All runs
        </Link>
      }
    >
      {error && <ErrorState error={error} retry={() => void refetch()} />}
      {!data && !error && <Skeleton rows={4} />}
      {data?.length === 0 && <EmptyState title="No runs yet">A run checks listings, reads reviews and plans posts.</EmptyState>}
      {data && data.length > 0 && (
        <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
          {data.slice(0, 5).map((run) => (
            <li key={run.id} className="flex items-start justify-between gap-3 px-4 py-2.5">
              <span className="min-w-0">
                <Link href={`/runs${query({ client, run: run.id })}`} className="font-medium underline-offset-3 hover:underline">
                  {capital(run.parts.join(", "))}
                </Link>
                {!client && ` for ${clientName(run.client_id)}`}
                <span className="block text-meta text-muted">
                  <time dateTime={run.created_at}>{showTime(run.created_at)}</time>
                  {run.requested_by !== NOBODY && `, started by ${run.requested_by}`}
                  {run.status === "running" && `, ${run.steps_done} of ${run.steps_total} steps done`}
                </span>
              </span>
              <RunBadge status={run.status} />
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
