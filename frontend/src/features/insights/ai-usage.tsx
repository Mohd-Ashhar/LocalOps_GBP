"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { PeriodPicker, usePeriod } from "@/components/period";
import { Badge, BarChart, EmptyState, ErrorState, Figures, Section, Skeleton, TableBox, Tabs } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { addDays, count, plain, showCost, showDate, showSeconds, showShare } from "@/lib/format";
import { useScope, useSession } from "@/lib/session";

export function AiUsagePage() {
  const { client } = useScope();
  return (
    <>
      <PageHeader title="AI usage" about="What Claude was asked to do, and what we estimate it cost. The listing audit uses code only, so it costs nothing.">
        <PeriodPicker />
      </PageHeader>
      <Cost client={client} />
    </>
  );
}

const useUsage = (group: string, client: string | null, days: number) =>
  useQuery({
    queryKey: ["usage", client, days, group] as const,
    queryFn: () => api.get<Schemas["Usage"]>(`/usage${query({ group_by: group, client_id: client, days })}`),
    // Another grouping of the same calls may keep the old table for a moment. Another client or period may not.
    placeholderData: (previous, before) => (before?.queryKey[1] === client && before.queryKey[2] === days ? previous : undefined),
  });

function Cost({ client }: { client: string | null }) {
  const [group, setGroup] = useState("workflow");
  const days = usePeriod();
  const { data, error, refetch } = useUsage(group, client, days);
  const me = useSession();
  const most = Math.max(...(data?.rows.map((row) => row.cost_usd) ?? [0]), 0);
  const named = (key: string) => {
    if (group === "client") return me.clientName(key);
    if (group === "day") return showDate(key);
    return group === "model" ? key : plain(key);
  };
  return (
    <Section title={`AI cost, last ${days} days`} aside={<Badge look="outline">Estimated, not your bill</Badge>}>
      {!data && !error && <Skeleton />}
      {data && data.total.calls > 0 && (
        <>
          <CostFigures usage={data} />
          <Daily client={client} days={days} />
        </>
      )}
      <Tabs
        label="Group cost by"
        value={group}
        choices={["workflow", "task", "model", "client", "day"].map((key) => ({ key, label: `By ${key}` }))}
        onChange={setGroup}
      />
      {error && <ErrorState error={error} retry={() => void refetch()} />}
      {data && data.rows.length === 0 && <EmptyState title={`No AI calls in the last ${days} days`}>The listing audit uses code only, so it costs nothing.</EmptyState>}
      {data && data.rows.length > 0 && (
        <TableBox>
          <table className="grid-table min-w-240">
            <thead>
              <tr>
                <th>{plain(group)}</th>
                <th className="w-[26%]">Estimated cost</th>
                <th className="num">Share</th>
                <th className="num">Calls</th>
                <th className="num">Failed</th>
                <th className="num">Tokens in</th>
                <th className="num">From cache</th>
                <th className="num">Tokens out</th>
                <th className="num">Average time</th>
                <th className="num">95% within</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.key}>
                  <td className="whitespace-nowrap">{named(row.key)}</td>
                  <td>
                    <span className="flex items-center gap-2">
                      <span
                        aria-hidden
                        className="h-2 min-w-0.5 rounded-r bg-accent"
                        style={{ width: `${most ? (75 * row.cost_usd) / most : 0}%` }}
                      />
                      {showCost(row.cost_usd)}
                    </span>
                  </td>
                  <UsageCells row={row} />
                </tr>
              ))}
              <tr className="font-semibold">
                <td>Total</td>
                <td>{showCost(data.total.cost_usd)}</td>
                <UsageCells row={data.total} />
              </tr>
            </tbody>
          </table>
        </TableBox>
      )}
      {data && (
        <p className="mt-2 text-muted">
          {data.note} Prices checked on {showDate(data.prices_checked)}. {count(data.total.calls, "call")} in total.
        </p>
      )}
    </Section>
  );
}

const INDIA = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }); // the days are counted there

/** What each day cost. The same numbers are in the table under "By day". */
function Daily({ client, days }: { client: string | null; days: number }) {
  const { data } = useUsage("day", client, days);
  if (!data || data.group_by !== "day") return <Skeleton rows={3} />;
  const today = INDIA.format(new Date());
  const bars = Array.from({ length: days + 1 }, (_, back) => {
    const day = addDays(today, back - days);
    const row = data.rows.find((one) => one.key === day);
    return { key: day, label: showDate(day), value: row?.cost_usd ?? 0, detail: row ? count(row.calls, "call") : "no calls" };
  });
  const highest = bars.reduce((most, bar) => (bar.value > most.value ? bar : most));
  return (
    <div className="panel mb-6">
      <h3 className="mb-5">Estimated cost per day</h3>
      <BarChart
        bars={bars}
        show={showCost}
        summary={`Estimated cost per day. ${showCost(data.total.cost_usd)} in all, and the most on ${highest.label}: ${showCost(highest.value)}. The table below has every day.`}
      />
    </div>
  );
}

/** Fractions of a cent matter here, so these costs are given per hundred texts. */
function CostFigures({ usage }: { usage: Schemas["Usage"] }) {
  const { total } = usage;
  const figures: [string, string][] = [
    ["Estimated cost", `${showCost(total.cost_usd)} for ${count(total.calls, "call")}`],
    ...usage.unit_costs.map((unit): [string, string] => [
      `100 ${unit.what === "reply" ? "replies" : "posts"} cost`,
      unit.each_usd === null ? "None written yet" : `${showCost(100 * unit.each_usd)} (${showCost(unit.cost_usd)} for ${unit.written})`,
    ]),
    ["Calls that failed", showShare(total.failed)],
    ["Calls tried again", showShare(total.retried)],
    ["Texts written again after a check", showShare(total.rewritten)],
    ["Average answer time", `${showSeconds(total.average_ms / 1000)}. 95% within ${showSeconds(total.slow_ms / 1000)}`],
  ];
  return <Figures of={figures} />;
}

const number = new Intl.NumberFormat("en-IN");

function UsageCells({ row }: { row: Schemas["UsageRow"] }) {
  return (
    <>
      <td className="num">{row.cost_share === null ? "" : `${Math.round(100 * row.cost_share)}%`}</td>
      <td className="num">{number.format(row.calls)}</td>
      <td className="num">{row.failed.count}</td>
      <td className="num">{number.format(row.input_tokens)}</td>
      <td className="num">{number.format(row.cached_tokens)}</td>
      <td className="num">{number.format(row.output_tokens)}</td>
      <td className="num">{showSeconds(row.average_ms / 1000)}</td>
      <td className="num">{showSeconds(row.slow_ms / 1000)}</td>
    </>
  );
}
