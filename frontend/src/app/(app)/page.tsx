"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Meter, Section, TableBox } from "@/components/parts";
import { CheckWarning, Empty, Failed, LaneTag, Loading, StatusTag } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { count, didWhat, showCost, showDate, showTime, TYPES } from "@/lib/format";
import { useFilters } from "@/lib/session";

export default function TodayPage() {
  const client = useFilters().get("client");
  const { data, error, refetch } = useQuery({
    queryKey: ["overview"],
    queryFn: () => api.get<Schemas["Overview"]>("/overview"),
  });
  const requests = useQuery({
    queryKey: ["confirmations"],
    queryFn: () => api.get<Schemas["ConfirmationOut"][]>("/confirmations"),
    refetchInterval: 60_000,
  });
  if (error) return <Failed error={error} retry={() => void refetch()} />;
  if (!data) return <Loading />;

  const clients = data.clients.filter((row) => !client || row.client_id === client);
  const attention = data.attention.filter((item) => !client || item.client_id === client);
  const sum = (field: "waiting" | "escalated" | "with_problems" | "not_checked" | "open_fixes" | "serious_fixes" | "ai_cost_usd") =>
    clients.reduce((total, row) => total + row[field], 0);
  const decisions = data.decisions.filter((one) => !client || one.client_id === client);
  const unfinished = clients.filter((row) => row.last_run && row.last_run.status !== "succeeded");
  const waiting = sum("waiting");

  return (
    <>
      <h1 className="max-w-[24ch] text-4xl leading-tight font-semibold tracking-tight">
        {waiting ? `${count(waiting, "item")} waiting for a decision` : "Nothing is waiting for a decision"}
      </h1>
      <p className="mt-2 max-w-prose text-quiet">
        {[
          sum("escalated") && `${sum("escalated")} escalated.`,
          sum("with_problems") && `${sum("with_problems")} must be edited before approval.`,
          sum("not_checked") && `${sum("not_checked")} waiting for a check.`,
          sum("open_fixes") && `${count(sum("open_fixes"), "listing fault")} open, ${sum("serious_fixes")} serious.`,
          !client && data.approved && `${data.approved} approved and ready to publish.`,
          !client && data.publishing && `${data.publishing} on the way to Google.`,
          !client && data.not_published && `${data.not_published} could not be published.`,
        ]
          .filter(Boolean)
          .join(" ")}
      </p>

      {requests.data && requests.data.length > 0 && (
        <p className="mt-5 bg-pulp-soft px-4 py-3 text-pulp-ink">
          Your AI assistant asks you to confirm {count(requests.data.length, "decision")}.{" "}
          <Link href="/confirm" className="font-semibold underline underline-offset-3">
            Look at {requests.data.length === 1 ? "it" : "them"}
          </Link>
        </p>
      )}

      {unfinished.length > 0 && (
        <Section title="Runs that need a look">
          <ul className="panel grid gap-3">
            {unfinished.map(({ client_id, client_name, last_run }) => (
              <li key={client_id}>
                <p className="flex flex-wrap items-center gap-2">
                  <strong>{client_name}</strong>
                  <StatusTag status={last_run!.status} />
                  <Link
                    href={`/operations${query({ client: client_id, run: last_run!.id })}`}
                    className="text-rind underline underline-offset-3"
                  >
                    Open the run
                  </Link>
                </p>
                {last_run!.error && <p className="text-quiet">{last_run!.error}</p>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section
        title="Look at these first"
        aside={
          <Link href={`/approvals${query({ client })}`} className="text-rind underline underline-offset-3">
            Open the whole queue
          </Link>
        }
      >
        {attention.length === 0 ? (
          <Empty title="No urgent items">Escalated reviews and serious listing faults appear here.</Empty>
        ) : (
          <ul className="grid gap-px overflow-hidden rounded-md bg-line lg:grid-cols-2">
            {attention.map((item) => (
              <li key={item.id} className="bg-white">
                <Link href={`/approvals${query({ client, item: item.id })}`} className="block px-5 py-4 hover:bg-rind-soft">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{item.title}</span>
                    {item.status === "PUBLISH_FAILED" ? <StatusTag status={item.status} /> : <LaneTag lane={item.lane} />}
                    <CheckWarning of={item} />
                  </span>
                  <span className="mt-1 line-clamp-2 text-quiet">
                    {TYPES[item.type]}: {item.preview || "no draft yet"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="Clients">
        <TableBox>
          <table className="grid-table min-w-200">
            <thead>
              <tr>
                <th>Client</th>
                <th className="num">Locations</th>
                <th className="num">Waiting</th>
                <th className="num">Escalated</th>
                <th className="num">Listing faults</th>
                <th className="w-52">Average listing score</th>
                <th>Last run</th>
                <th className="num">AI cost, 30 days</th>
              </tr>
            </thead>
            <tbody>
              {clients.map((row) => (
                <tr key={row.client_id}>
                  <td>
                    <Link href={`/clients?client=${row.client_id}`} className="font-semibold underline-offset-3 hover:underline">
                      {row.client_name}
                    </Link>
                  </td>
                  <td className="num">{row.locations}</td>
                  <td className="num">
                    <Link href={`/approvals?client=${row.client_id}`} className="underline underline-offset-3">
                      {row.waiting}
                    </Link>
                  </td>
                  <td className="num">{row.escalated}</td>
                  <td className="num">
                    <Link href={`/listings?client=${row.client_id}`} className="underline underline-offset-3">
                      {row.open_fixes}
                    </Link>
                    {row.serious_fixes > 0 && <span className="block text-quiet">{row.serious_fixes} serious</span>}
                  </td>
                  <td>
                    {row.average_score === null ? (
                      <span className="text-quiet">Not audited yet</span>
                    ) : (
                      <span className="flex items-center gap-3">
                        <span className="w-7">{row.average_score}</span>
                        <Meter value={row.average_score} label={`${row.average_score} out of 100`} />
                      </span>
                    )}
                  </td>
                  <td>
                    {row.last_run ? (
                      <span className="flex flex-wrap items-center gap-2">
                        As of {showDate(row.last_run.as_of)} <StatusTag status={row.last_run.status} />
                      </span>
                    ) : (
                      <span className="text-quiet">Never</span>
                    )}
                  </td>
                  <td className="num">{showCost(row.ai_cost_usd)}</td>
                </tr>
              ))}
              {clients.length > 1 && (
                <tr className="font-semibold">
                  <td colSpan={7}>All clients</td>
                  <td className="num">{showCost(sum("ai_cost_usd"))}</td>
                </tr>
              )}
            </tbody>
          </table>
        </TableBox>
        <p className="mt-2 text-quiet">AI cost is our estimate from token counts, not a bill. It leaves out evaluation runs, which belong to no client.</p>
      </Section>

      <Section title="Latest decisions">
        {decisions.length === 0 ? (
          <Empty title="No decisions yet">What people approve, edit and reject appears here.</Empty>
        ) : (
          <ul className="panel grid gap-2.5">
            {decisions.map((one) => (
              <li key={one.created_at + one.item_id}>
                <Link href={`/approvals${query({ client, item: one.item_id })}`} className="font-semibold underline-offset-3 hover:underline">
                  {one.title}
                </Link>
                : {one.user} {didWhat(one)}{" "}
                <time dateTime={one.created_at} className="text-quiet">
                  {showTime(one.created_at)}
                </time>
                {one.reason && <span className="block text-quiet">&ldquo;{one.reason}&rdquo;</span>}
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}
