import { Section, TableBox } from "@/components/parts";
import type { Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";

/** Things we noticed but cannot settle from the data. They are never counted as issues. */
export function Questions({ rows }: { rows: Schemas["AdvisoryOut"][] }) {
  const { clientName } = useSession();
  return (
    <Section title="Questions for the client">
      <TableBox>
        <table className="grid-table min-w-150">
          <thead>
            <tr>
              <th>About</th>
              <th>What we saw</th>
              <th>Ask</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td className="whitespace-nowrap">{row.listing_id ?? row.location_id ?? clientName(row.client_id)}</td>
                <td className="max-w-md">{row.observation}</td>
                <td className="max-w-md">{row.question}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </Section>
  );
}
