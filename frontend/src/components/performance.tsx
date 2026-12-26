import { useQuery } from "@tanstack/react-query";

import { Section, TableBox } from "@/components/parts";
import { Failed } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { area, showDate } from "@/lib/format";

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
export function Performance({ client }: { client: string }) {
  const { data, error } = useQuery({
    queryKey: ["performance", client],
    queryFn: () => api.get<Schemas["PerformanceOut"]>(`/performance${query({ client_id: client })}`),
  });
  if (error) return <Failed error={error} />;
  if (!data || data.locations.length === 0) return null;
  return (
    <Section
      title="Performance on Google"
      aside={data.until && <span className="text-quiet">{`${data.days} days up to ${showDate(data.until)}, and the ${data.days} days before`}</span>}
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
              {data.locations.map((place) => (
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
  if (figure.value === null) return <span className="text-quiet">Not available</span>;
  return (
    <>
      <span className="tabular-nums">{figure.value.toLocaleString("en-IN")}</span>
      <span className="block text-quiet">
        {figure.days < days
          ? `Only ${figure.days} of ${days} days`
          : figure.before !== null && `Before: ${figure.before.toLocaleString("en-IN")}`}
      </span>
    </>
  );
}
