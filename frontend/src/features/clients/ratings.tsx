"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge, EmptyState, Section, TableBox, Tabs } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { area, count, plain } from "@/lib/format";
import { clientHref, locationHref } from "@/lib/navigation";

/** What a run that includes reviews saves for each location. */
export type Weekly = {
  avg_rating_last_28_days: number | null;
  avg_rating_prior_28_days: number | null;
  reviews_last_28_days: number;
  rating_trend: string;
  summary: string;
  [theme: `theme_${number}`]: string | null;
  [counted: `theme_${number}_count`]: number | null;
};

const TRENDS: Record<string, string> = {
  up: "Up from",
  down: "Down from",
  steady: "Steady at",
};
const VIEWS = [
  { key: "", label: "All" },
  { key: "down", label: "Falling" },
  { key: "up", label: "Rising" },
  { key: "steady", label: "Steady" },
];

/** The rating of the last 28 days, next to the 28 before. A trend is only named when the backend found enough reviews. */
export function Rating({ week }: { week: Weekly | null }) {
  if (!week) return <span className="text-muted">Not read yet</span>;
  if (week.avg_rating_last_28_days == null) return <span className="text-muted">No reviews</span>;
  const before = week.avg_rating_prior_28_days;
  return (
    <>
      <span className="font-semibold tabular-nums">{week.avg_rating_last_28_days.toFixed(1)}</span>
      <span className="text-muted"> from {count(week.reviews_last_28_days, "review")}</span>
      <span className={`block text-meta ${week.rating_trend === "down" ? "font-medium text-danger" : "text-muted"}`}>
        {TRENDS[week.rating_trend] && before != null ? `${TRENDS[week.rating_trend]} ${before.toFixed(1)}` : "Too few to show a trend"}
      </span>
    </>
  );
}

/** For one client in the order of its record. For several, those that fall come first. */
export function LocationRatings({ clients }: { clients: Schemas["ClientDetail"][] }) {
  const [view, setView] = useState("");
  const many = clients.length > 1;
  const rows = clients.flatMap((client) => client.locations.map((place) => ({ client, place, week: place.summary as Weekly | null })));
  const has = (key: string) => rows.filter(({ week }) => !key || week?.rating_trend === key);
  const fall = ({ week }: (typeof rows)[number]) =>
    week?.avg_rating_last_28_days == null ? 99 : week.avg_rating_last_28_days - (week.avg_rating_prior_28_days ?? week.avg_rating_last_28_days);
  const shown = many ? has(view).toSorted((a, b) => fall(a) - fall(b)) : has(view);
  return (
    <Section title="Locations and ratings" about="The last 28 days against the 28 before, counted by the latest run that read reviews.">
      <Tabs label="Trend" value={view} choices={VIEWS.map((one) => ({ ...one, count: has(one.key).length }))} onChange={setView} />
      {shown.length === 0 ? (
        <EmptyState title="No location in this group" icon="location" />
      ) : (
        <TableBox>
          <table className="grid-table min-w-200">
            <thead>
              <tr>
                <th>Location</th>
                {many && <th>Client</th>}
                <th>Rating, last 28 days</th>
                <th>Top themes</th>
                <th className="w-[40%]">This week</th>
              </tr>
            </thead>
            <tbody>
              {shown.map(({ client, place, week }) => (
                <tr key={client.client_id + place.location_id}>
                  <td>
                    <Link href={locationHref(client.client_id, place.location_id)} className="font-semibold underline-offset-3 hover:underline">
                      {area(place.name)}
                    </Link>{" "}
                    {place.status !== "open" && <Badge tone="warning">{plain(place.status)}</Badge>}
                  </td>
                  {many && (
                    <td>
                      <Link href={clientHref(client.client_id)} className="underline-offset-3 hover:underline">
                        {client.client_name}
                      </Link>
                    </td>
                  )}
                  <td>
                    <Rating week={week} />
                  </td>
                  <td>
                    {week &&
                      [1, 2, 3].map((n) => {
                        const theme = week[`theme_${n}`];
                        return theme ? (
                          <span key={n} className="block">
                            {plain(theme)}, {week[`theme_${n}_count`]}
                          </span>
                        ) : null;
                      })}
                  </td>
                  <td>{week?.summary ?? <span className="text-muted">Appears after a run that includes reviews</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
    </Section>
  );
}
