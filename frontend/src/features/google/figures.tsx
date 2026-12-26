import { useQuery } from "@tanstack/react-query";

import { MockBadge } from "@/components/status";
import { ErrorState, Section, TableBox } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { area, showDate } from "@/lib/format";
import { useGoogleStates } from "@/lib/queries";

type Figure = Schemas["FigureOut"];

const FIGURES: Record<string, string> = {
  impressions: "Impressions",
  website_clicks: "Website clicks",
  calls: "Calls",
  directions: "Directions",
  messages: "Messages",
  bookings: "Bookings",
};

/** Google's own figures. A figure it does not have is named, because it is not the same as 0. */
export function Performance({ client, location }: { client: string; location?: string }) {
  const { data, error } = useQuery({
    queryKey: ["performance", client],
    queryFn: () => api.get<Schemas["PerformanceOut"]>(`/performance${query({ client_id: client })}`),
  });
  const mock = useGoogleStates(client)[0]?.data?.connected_to === "mock";
  if (error) return <ErrorState error={error} />;
  const places = data?.locations.filter((place) => !location || place.location_id === location) ?? [];
  if (!data || places.length === 0) return null;
  return (
    <Section
      title="Performance on Google"
      about={data.until && `${data.days} days up to ${showDate(data.until)}, and the ${data.days} days before.`}
      aside={mock && <MockBadge />}
    >
      {!data.until && <p className="panel">Google has sent no figures yet. They come some days late.</p>}
      {data.until && (
        <TableBox>
          <table className="grid-table min-w-220">
            <thead>
              <tr>
                <th>Location</th>
                {Object.values(FIGURES).map((name) => (
                  <th key={name}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {places.map((place) => (
                <tr key={place.location_id}>
                  <td className="font-semibold">{area(place.name)}</td>
                  {Object.keys(FIGURES).map((name) => (
                    <td key={name}>
                      <Shown figure={place.figures[name]} days={data.days} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
    </Section>
  );
}

function Shown({ figure, days }: { figure: Figure; days: number }) {
  if (figure.value === null) return <span className="text-muted">Not available</span>;
  return (
    <>
      <span className="tabular-nums">{figure.value.toLocaleString("en-IN")}</span>
      <span className="block text-meta text-muted">
        {figure.days < days
          ? `Only ${figure.days} of ${days} days`
          : figure.before !== null && `Before: ${figure.before.toLocaleString("en-IN")}`}
      </span>
    </>
  );
}
