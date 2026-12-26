"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { GoogleSection } from "@/components/google";
import { Section, TableBox, Tabs } from "@/components/parts";
import { Failed, Loading, PageHead, Tag } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { area, count, plain } from "@/lib/format";
import { useFilters, useSession } from "@/lib/session";

type Weekly = {
  avg_rating_last_28_days: number | null;
  avg_rating_prior_28_days: number | null;
  reviews_last_28_days: number;
  rating_trend: string;
  summary: string;
  [theme: `theme_${number}`]: string | null;
  [counted: `theme_${number}_count`]: number | null;
};

export default function ClientsPage() {
  const me = useSession();
  const { get, set } = useFilters();
  const id = get("client") ?? me.clients[0]?.client_id;
  const { data, error, refetch } = useQuery({
    queryKey: ["client", id],
    queryFn: () => api.get<Schemas["ClientDetail"]>(`/clients/${id}`),
    enabled: Boolean(id),
  });
  return (
    <>
      <PageHead title="Clients" />
      <Tabs
        label="Client"
        value={id ?? ""}
        choices={me.clients.map((client) => ({ key: client.client_id, label: client.client_name }))}
        onChange={(key) => set({ client: key, google: null })}
      />
      {error && <Failed error={error} retry={() => void refetch()} />}
      {!data && !error && <Loading />}
      {data && <Client client={data} />}
      {data && <GoogleSection key={data.client_id} client={data} />}
    </>
  );
}

function Client({ client }: { client: Schemas["ClientDetail"] }) {
  const rules = client.rules as { max_emojis: number; reply_max_characters: number; healthcare: boolean };
  return (
    <>
      <div className="panel grid gap-x-10 gap-y-5 md:grid-cols-2">
        <div>
          <h2 className="text-lg font-semibold">Brand voice</h2>
          <p className="mt-1 max-w-prose">{client.brand_voice}</p>
          <h3 className="mt-4 text-lg font-semibold">Never say</h3>
          <ul className="mt-1.5 flex flex-wrap gap-1.5">
            {client.never_say.map((phrase) => (
              <li key={phrase}>
                <Tag tone="alarm">{phrase}</Tag>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h2 className="text-lg font-semibold">What code enforces</h2>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            <li>{rules.max_emojis ? `At most ${count(rules.max_emojis, "emoji")}` : "No emojis"}</li>
            <li>Replies of {rules.reply_max_characters} characters or fewer</li>
            <li>No links, phone numbers, refunds or admissions of fault</li>
            {rules.healthcare && <li>Never implies that a reviewer is a patient</li>}
          </ul>
          {client.escalation_contact && (
            <p className="mt-4">
              <span className="text-quiet">Escalations go to</span> {client.escalation_contact}
              <span className="block text-quiet">Internal only. It is never used in a reply.</span>
            </p>
          )}
        </div>
      </div>

      <Section title="Locations">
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
                        href={`/listings${query({ client: client.client_id })}`}
                        className="font-semibold underline-offset-3 hover:underline"
                      >
                        {area(place.name)}
                      </Link>
                      <span className="block text-quiet">{place.location_id}</span>
                      {place.status !== "open" && <Tag tone="pulp">{plain(place.status)}</Tag>}
                    </td>
                    <td>
                      {place.address}
                      <span className="block text-quiet">{place.phone}</span>
                    </td>
                    <td>
                      {weekly?.avg_rating_last_28_days != null ? (
                        <>
                          {weekly.avg_rating_last_28_days.toFixed(1)}
                          <span className="text-quiet"> from {count(weekly.reviews_last_28_days, "review")}</span>
                          <span className="block text-quiet">{TRENDS[weekly.rating_trend] ?? plain(weekly.rating_trend)}</span>
                        </>
                      ) : (
                        <span className="text-quiet">No reviews</span>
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
                    <td>{weekly?.summary ?? <span className="text-quiet">Appears after a run that includes reviews</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableBox>
      </Section>
    </>
  );
}

const TRENDS: Record<string, string> = {
  up: "Up on the 28 days before",
  down: "Down on the 28 days before",
  steady: "Steady",
  "not enough reviews": "Too few to show a trend",
};
