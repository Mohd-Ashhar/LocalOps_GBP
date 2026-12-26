"use client";

import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { RunBadge } from "@/components/status";
import { Badge, ButtonLink, ErrorState, Meter, Skeleton, TableBox } from "@/components/ui";
import { query, type Schemas } from "@/lib/api";
import { count, showDate } from "@/lib/format";
import { useClient, useOverview } from "@/lib/queries";
import { useScope } from "@/lib/session";

import { LocationRatings } from "./ratings";

export function ClientsPage() {
  const { client } = useScope();
  return client ? <OneClient key={client} id={client} /> : <AllClients />;
}

function OneClient({ id }: { id: string }) {
  const { data, error, refetch } = useClient(id);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  return (
    <>
      <PageHeader title={data.client_name} about="Brand rules, locations and ratings">
        <ButtonLink href={`/google${query({ client: id })}`} icon="google">
          Google connection
        </ButtonLink>
      </PageHeader>
      <Client client={data} />
    </>
  );
}

function AllClients() {
  const { data, error, refetch } = useOverview();
  return (
    <>
      <PageHeader title="Clients" about="Choose a client to see its brand rules, locations and ratings." />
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
                <Link href={link("clients", row.client_id)} className="font-semibold underline-offset-3 hover:underline">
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

function Client({ client }: { client: Schemas["ClientDetail"] }) {
  const rules = client.rules as { max_emojis: number; reply_max_characters: number; healthcare: boolean };
  return (
    <>
      <div className="panel grid gap-x-10 gap-y-5 md:grid-cols-2">
        <div>
          <h2 className="text-section font-semibold">Brand voice</h2>
          <p className="mt-1 max-w-prose">{client.brand_voice}</p>
          <h3 className="mt-4 text-section font-semibold">Never say</h3>
          <ul className="mt-1.5 flex flex-wrap gap-1.5">
            {client.never_say.map((phrase) => (
              <li key={phrase}>
                <Badge tone="danger">{phrase}</Badge>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h2 className="text-section font-semibold">What code enforces</h2>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            <li>{rules.max_emojis ? `At most ${count(rules.max_emojis, "emoji")}` : "No emojis"}</li>
            <li>Replies of {rules.reply_max_characters} characters or fewer</li>
            <li>No links, phone numbers, refunds or admissions of fault</li>
            {rules.healthcare && <li>Never implies that a reviewer is a patient</li>}
          </ul>
          {client.escalation_contact && (
            <p className="mt-4">
              <span className="text-muted">Escalations go to</span> {client.escalation_contact}
              <span className="block text-muted">Internal only. It is never used in a reply.</span>
            </p>
          )}
        </div>
      </div>

      <LocationRatings client={client} />
    </>
  );
}
