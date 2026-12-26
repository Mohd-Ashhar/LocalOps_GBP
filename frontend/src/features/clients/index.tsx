"use client";

import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { RunBadge } from "@/components/status";
import { ErrorState, Meter, Skeleton, TableBox } from "@/components/ui";
import { query, type Schemas } from "@/lib/api";
import { showDate } from "@/lib/format";
import { clientHref } from "@/lib/navigation";
import { useOverview } from "@/lib/queries";

export function ClientsPage() {
  const { data, error, refetch } = useOverview();
  return (
    <>
      <PageHeader title="Clients" about="Choose a client to see its locations, brand rules and connections." />
      {error && <ErrorState error={error} retry={() => void refetch()} />}
      {!data && !error && <Skeleton />}
      {data && <ClientTable rows={data.clients} />}
    </>
  );
}

/** How each client stands. Every number is a count, or the listing score that the audit saves. */
export function ClientTable({ rows }: { rows: Schemas["ClientOverview"][] }) {
  const link = (page: string, client: string, more = {}) => `/${page}${query({ client, ...more })}`;
  return (
    <TableBox>
      <table className="grid-table min-w-220">
        <thead>
          <tr>
            <th>Client</th>
            <th className="num">Locations</th>
            <th className="num">Waiting for approval</th>
            <th className="num">Escalated</th>
            <th className="num">Open listing issues</th>
            <th className="w-44">Average listing score</th>
            <th>Last run</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.client_id}>
              <td>
                <Link href={clientHref(row.client_id)} className="font-semibold underline-offset-3 hover:underline">
                  {row.client_name}
                </Link>
              </td>
              <td className="num">{row.locations}</td>
              <td className="num">
                <Link href={link("approvals", row.client_id)} className="link">
                  {row.waiting}
                </Link>
              </td>
              <td className="num">
                {row.escalated ? (
                  <Link href={link("approvals", row.client_id, { view: "escalated" })} className="font-semibold text-danger underline underline-offset-3">
                    {row.escalated}
                  </Link>
                ) : (
                  0
                )}
              </td>
              <td className="num">
                <Link href={link("listings", row.client_id)} className="link">
                  {row.open_fixes}
                </Link>
                {row.serious_fixes > 0 && <span className="block text-meta text-muted">{row.serious_fixes} serious</span>}
              </td>
              <td>
                {row.average_score === null ? (
                  <span className="text-muted">Not audited yet</span>
                ) : (
                  <span className="flex items-center gap-2.5">
                    <span className="w-7 text-right">{row.average_score}</span>
                    <Meter value={row.average_score} label={`${row.average_score} out of 100`} />
                  </span>
                )}
              </td>
              <td className="whitespace-nowrap">
                {row.last_run ? (
                  <span className="flex items-center gap-2">
                    {showDate(row.last_run.created_at)}
                    {row.last_run.status !== "succeeded" && <RunBadge status={row.last_run.status} />}
                  </span>
                ) : (
                  <span className="text-muted">Never</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  );
}
