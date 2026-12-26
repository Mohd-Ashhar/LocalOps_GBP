import Link from "next/link";

import { Badge, Section, TableBox } from "@/components/ui";
import { query, type Schemas } from "@/lib/api";
import { area, count, plain } from "@/lib/format";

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
  up: "Up on the 28 days before",
  down: "Down on the 28 days before",
  steady: "Steady",
  "not enough reviews": "Too few to show a trend",
};

export function LocationRatings({ client }: { client: Schemas["ClientDetail"] }) {
  return (
    <Section title="Locations and ratings">
      <TableBox>
        <table className="grid-table min-w-220">
          <thead>
            <tr>
              <th>Location</th>
              <th className="w-[24%]">Client record</th>
              <th>Rating, last 28 days</th>
              <th>Top themes</th>
              <th className="w-[28%]">This week</th>
            </tr>
          </thead>
          <tbody>
            {client.locations.map((place) => {
              const weekly = place.summary as Weekly | null;
              return (
                <tr key={place.location_id}>
                  <td>
                    <Link
                      href={`/listings${query({ client: client.client_id, location: place.location_id })}`}
                      className="font-semibold underline-offset-3 hover:underline"
                    >
                      {area(place.name)}
                    </Link>
                    <span className="block text-muted">{place.location_id}</span>
                    {place.status !== "open" && <Badge tone="warning">{plain(place.status)}</Badge>}
                  </td>
                  <td>
                    {place.address}
                    <span className="block text-muted">{place.phone}</span>
                  </td>
                  <td>
                    {weekly?.avg_rating_last_28_days != null ? (
                      <>
                        {weekly.avg_rating_last_28_days.toFixed(1)}
                        <span className="text-muted"> from {count(weekly.reviews_last_28_days, "review")}</span>
                        <span className="block text-muted">{TRENDS[weekly.rating_trend] ?? plain(weekly.rating_trend)}</span>
                      </>
                    ) : (
                      <span className="text-muted">No reviews</span>
                    )}
                  </td>
                  <td>
                    {weekly &&
                      [1, 2, 3].map((n) => {
                        const theme = weekly[`theme_${n}`];
                        return theme ? (
                          <span key={n} className="block">
                            {plain(theme)}, {weekly[`theme_${n}_count`]}
                          </span>
                        ) : null;
                      })}
                  </td>
                  <td>{weekly?.summary ?? <span className="text-muted">Appears after a run that includes reviews</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableBox>
    </Section>
  );
}
