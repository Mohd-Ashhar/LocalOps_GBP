import { EmptyState, TableBox } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { plain, showDate } from "@/lib/format";
import { useSession } from "@/lib/session";

import type { Post } from ".";

export function Offers({ offers, posts }: { offers: Schemas["OfferOut"][]; posts: Post[] }) {
  if (offers.length === 0)
    return (
      <EmptyState title="No offers from the client" icon="calendar">
        Posts are only ever written about offers the client gave us, so without one nothing is planned.
      </EmptyState>
    );
  return (
    <section aria-label="Offers">
      <TableBox>
        <table className="grid-table min-w-180">
          <thead>
            <tr>
              <th>Offer</th>
              <th className="w-[40%]">Terms, exactly as the client wrote them</th>
              <th>Runs</th>
              <th>Days</th>
              <th className="num">Locations</th>
              <th className="num">Posts</th>
            </tr>
          </thead>
          <tbody>
            {offers.map((offer) => (
              <tr key={offer.offer_id}>
                <td className="font-semibold">{offer.title}</td>
                <td>{offer.details}</td>
                <td>
                  {showDate(offer.start_date)}
                  {offer.end_date !== offer.start_date && ` to ${showDate(offer.end_date)}`}
                </td>
                <td>{offer.allowed_days.length === 7 ? "Every day" : offer.allowed_days.map(plain).join(", ")}</td>
                <td className="num">{offer.location_ids.length}</td>
                <td className="num">{posts.filter((post) => post.offer_id === offer.offer_id).length}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </section>
  );
}

export function LeftOut({ rows, offers }: { rows: Schemas["ExclusionOut"][]; offers: Schemas["OfferOut"][] }) {
  const { clientName } = useSession();
  const title = (id: string | null) => (id ? (offers.find((offer) => offer.offer_id === id)?.title ?? id) : "Any offer");
  if (rows.length === 0)
    return (
      <EmptyState title="Nothing was left out" icon="check">
        When an offer cannot be posted for a location or a week, the reason is listed here.
      </EmptyState>
    );
  return (
    <section aria-label="Left out, and why">
      <TableBox>
        <table className="grid-table min-w-120">
          <thead>
            <tr>
              <th>Offer</th>
              <th>Location</th>
              <th>Week</th>
              <th className="w-1/2">Reason</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td>{title(row.offer_id)}</td>
                <td>{row.location_id ?? `All of ${clientName(row.client_id)}`}</td>
                <td>{row.week ?? "All"}</td>
                <td>{row.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </section>
  );
}
