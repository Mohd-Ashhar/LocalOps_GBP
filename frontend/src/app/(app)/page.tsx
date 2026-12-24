"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Meter, Section, TableBox } from "@/components/parts";
import { Empty, Failed, LaneTag, Loading, StatusTag, Tag } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { count, showCost, showDate, TYPES } from "@/lib/format";
import { useFilters } from "@/lib/session";

export default function TodayPage() {
  const client = useFilters().get("client");
  const { data, error, refetch } = useQuery({
    queryKey: ["overview"],
    queryFn: () => api.get<Schemas["Overview"]>("/overview"),
  });
  if (error) return <Failed error={error} retry={() => void refetch()} />;
  if (!data) return <Loading />;

  const clients = data.clients.filter((row) => !client || row.client_id === client);
  const attention = data.attention.filter((item) => !client || item.client_id === client);
  const sum = (field: "waiting" | "escalated" | "with_problems") =>
    clients.reduce((total, row) => total + row[field], 0);
  const waiting = sum("waiting");

  return (
    <>
      <h1 className="max-w-[24ch] text-4xl leading-tight font-semibold tracking-tight">
        {waiting ? `${count(waiting, "item")} waiting for a decision` : "Nothing is waiting for a decision"}
      </h1>
      <p className="mt-2 max-w-prose text-quiet">
        {[
          sum("escalated") && `${sum("escalated")} escalated.`,
          sum("with_problems") && `${sum("with_problems")} must be edited before anyone can approve them.`,
          !client && data.approved && `${data.approved} approved and ready to publish.`,
        ]
          .filter(Boolean)
          .join(" ")}
      </p>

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
                    <LaneTag lane={item.lane} />
                    {item.problems > 0 && <Tag tone="alarm">Needs editing</Tag>}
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
          <table className="grid-table min-w-180">
            <thead>
              <tr>
                <th>Client</th>
                <th className="num">Locations</th>
                <th className="num">Waiting</th>
                <th className="num">Escalated</th>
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
            </tbody>
          </table>
        </TableBox>
        <p className="mt-2 text-quiet">AI cost is our estimate from token counts, not a bill.</p>
      </Section>
    </>
  );
}
