"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { PeopleAndDrafts } from "@/components/feedback";
import { Download, Figures, Section, TableBox, Tabs } from "@/components/parts";
import { AssistantTraffic, GoogleTraffic } from "@/components/traffic";
import { Button, Empty, Failed, Loading, PageHead, StatusTag } from "@/components/ui";
import { api, query, type Run, type Schemas } from "@/lib/api";
import { capital, count, plain, showCost, showDate, showSeconds, showShare, showTime } from "@/lib/format";
import { useFilters, useSession } from "@/lib/session";

const ACTIVE = ["queued", "running"];
const PARTS = [
  { key: "listings", label: "Listings", ai: false },
  { key: "reviews", label: "Reviews", ai: true },
  { key: "content", label: "Content", ai: true },
];
const FILES: [string, string][] = [
  ["listing_audit.csv", "Listing issues"],
  ["listing_scores.csv", "Completeness scores"],
  ["review_replies.csv", "Decisions and replies for unreplied reviews"],
  ["weekly_summary.csv", "Weekly summary per location"],
  ["post_plan.csv", "Four-week post plan"],
  ["review_decisions_all.csv", "Decisions for every review"],
  ["accepted_differences.csv", "Differences we accepted, and why"],
  ["audit_advisories.csv", "Questions for the client"],
  ["post_exclusions.csv", "Posts left out, and why"],
];

export default function OperationsPage() {
  const me = useSession();
  const { get, set } = useFilters();
  const client = get("client");
  const chosen = get("run");
  const { data, error, refetch } = useQuery({
    queryKey: ["runs", client],
    queryFn: () => api.get<Run[]>(`/runs${query({ client_id: client })}`),
    // Progress is only worth asking for while something is running.
    refetchInterval: (state) => (state.state.data?.some((run) => ACTIVE.includes(run.status)) ? 1500 : false),
  });
  return (
    <>
      <PageHead title="Operations" />
      {me.role !== "viewer" && <StartRun client={client} />}

      <Section title="Runs">
        {error && <Failed error={error} retry={() => void refetch()} />}
        {!data && !error && <Loading />}
        {data?.length === 0 && <Empty title="No runs yet" />}
        {data && data.length > 0 && (
          <TableBox>
            <table className="grid-table min-w-220">
              <thead>
                <tr>
                  <th>Started</th>
                  <th>Client</th>
                  <th>As of</th>
                  <th>Parts</th>
                  <th>Status</th>
                  <th className="num">Time</th>
                  <th className="num">Steps</th>
                  <th className="num">AI calls</th>
                  <th className="num">AI cost</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {data.map((run) => (
                  <tr key={run.id} className={run.id === chosen ? "bg-rind-soft" : ""}>
                    <td>
                      {showTime(run.created_at)}
                      <span className="block text-quiet">{run.requested_by}</span>
                    </td>
                    <td>{me.clientName(run.client_id)}</td>
                    <td className="whitespace-nowrap">{showDate(run.as_of)}</td>
                    <td>{run.parts.map(plain).join(", ")}</td>
                    <td>
                      <StatusTag status={run.status} />
                      {run.error && <span className="mt-1 block max-w-80 text-quiet">{run.error}</span>}
                    </td>
                    <td className="num whitespace-nowrap">{run.seconds !== null && showSeconds(run.seconds)}</td>
                    <td className="num">
                      {run.steps_done} of {run.steps_total}
                      {run.steps_failed > 0 && <span className="block text-alarm">{run.steps_failed} failed</span>}
                    </td>
                    <td className="num">{run.ai_calls}</td>
                    <td className="num">{showCost(run.ai_cost_usd)}</td>
                    <td>
                      <Button look="link" className="py-0!" onClick={() => set({ run: run.id === chosen ? null : run.id })}>
                        {run.id === chosen ? "Hide steps" : "Show steps"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
        )}
      </Section>
      {chosen && <RunSteps id={chosen} />}
      <Cost client={client} />
      <PeopleAndDrafts client={client} />
      <GoogleTraffic client={client} />
      <AssistantTraffic mine={me.role !== "admin"} />

      <Section title="Downloads">
        <ul className="panel grid gap-x-10 gap-y-2 md:grid-cols-2">
          {FILES.map(([file, label]) => (
            <li key={file}>
              <Download file={file} client={client}>
                {label}
              </Download>
              <span className="ml-2 text-quiet">{file}</span>
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}

function StartRun({ client }: { client: string | null }) {
  const me = useSession();
  const queries = useQueryClient();
  const { set } = useFilters();
  const system = useQuery({ queryKey: ["system"], queryFn: () => api.get<Schemas["SystemStatus"]>("/system") });
  const noAi = system.data?.ai_configured === false;
  const start = useMutation({
    mutationFn: (body: Schemas["RunIn"]) => api.post<Run>("/runs", body),
    onSuccess: (run) => {
      set({ run: run.id });
      void queries.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    start.mutate({
      client_id: String(form.get("client")),
      as_of: String(form.get("as_of")),
      parts: form.getAll("parts") as Schemas["RunIn"]["parts"],
    });
  }
  return (
    <form onSubmit={submit} className="panel flex flex-wrap items-end gap-x-6 gap-y-4" aria-label="Start a run">
      <label>
        <span className="mb-1 block text-quiet">Client</span>
        <select key={client} name="client" defaultValue={client ?? me.clients[0]?.client_id} className="field">
          {me.clients.map((c) => (
            <option key={c.client_id} value={c.client_id}>
              {c.client_name}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span className="mb-1 block text-quiet">As of</span>
        <input type="date" name="as_of" required defaultValue={new Date().toLocaleDateString("en-CA")} className="field" />
      </label>
      <fieldset className="flex flex-wrap gap-x-5 gap-y-2 py-2">
        <legend className="sr-only">Parts</legend>
        {PARTS.map((part) => (
          <label key={part.key} className="flex items-center gap-2">
            <input
              key={String(noAi)}
              type="checkbox"
              name="parts"
              value={part.key}
              defaultChecked={!(part.ai && noAi)}
              disabled={part.ai && noAi}
              className="size-4 accent-rind"
            />
            {part.label}
          </label>
        ))}
      </fieldset>
      <Button type="submit" look="main" disabled={start.isPending}>
        Start run
      </Button>
      <p className="w-full text-quiet">
        {noAi
          ? "Reviews and content need a Claude API key. The listing audit runs without one."
          : "A run proposes changes for approval. It never overwrites a decision that someone already made."}
      </p>
      {start.error && (
        <div className="w-full">
          <Failed error={start.error} />
        </div>
      )}
    </form>
  );
}

function RunSteps({ id }: { id: string }) {
  const me = useSession();
  const queries = useQueryClient();
  const { data, error } = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.get<Schemas["RunDetail"]>(`/runs/${id}`),
    refetchInterval: (state) => (state.state.data && ACTIVE.includes(state.state.data.run.status) ? 1500 : false),
  });
  const change = useMutation({
    mutationFn: (what: "cancel" | "resume") => api.post<Run>(`/runs/${id}/${what}`),
    onSettled: () => {
      void queries.invalidateQueries({ queryKey: ["run", id] });
      void queries.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  if (error) return <Failed error={error} />;
  if (!data) return <Loading />;
  const { run, steps, times } = data;
  const kinds = [...new Set(steps.map((step) => step.kind))];
  const failed = steps.filter((step) => step.status === "failed");
  return (
    <Section
      title={`Steps in the run of ${showTime(run.created_at)}`}
      aside={
        me.role !== "viewer" && (
          <span className="flex gap-2">
            {ACTIVE.includes(run.status) && (
              <Button disabled={change.isPending} onClick={() => change.mutate("cancel")}>
                Cancel run
              </Button>
            )}
            {["failed", "partial", "cancelled"].includes(run.status) && (
              <Button look="main" disabled={change.isPending} onClick={() => change.mutate("resume")}>
                Resume run
              </Button>
            )}
          </span>
        )
      }
    >
      {run.error && <p className="mb-3 border-l-4 border-alarm bg-alarm-soft px-4 py-3">{run.error}</p>}
      {change.error && <Failed error={change.error} />}
      <TableBox>
        <table className="grid-table min-w-180">
          <thead>
            <tr>
              <th>Step</th>
              <th className="num">Done</th>
              <th className="num">Failed</th>
              <th className="num">Left</th>
              <th className="num">Tried again</th>
              <th className="num">Average time</th>
              <th className="num">Slowest</th>
            </tr>
          </thead>
          <tbody>
            {kinds.map((kind) => {
              const these = steps.filter((step) => step.kind === kind);
              const done = these.filter((step) => step.status === "succeeded").length;
              const bad = these.filter((step) => step.status === "failed").length;
              const time = times.find((one) => one.kind === kind);
              return (
                <tr key={kind}>
                  <td>{STEPS[kind] ?? plain(kind)}</td>
                  <td className="num">{done}</td>
                  <td className={`num ${bad ? "font-semibold text-alarm" : ""}`}>{bad}</td>
                  <td className="num">{these.length - done - bad}</td>
                  <td className="num">{these.filter((step) => step.attempts > 1).length}</td>
                  <td className="num">{time && showSeconds(time.average_seconds)}</td>
                  <td className="num">{time && showSeconds(time.slowest_seconds)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableBox>
      {failed.length > 0 && (
        <ul className="mt-3 grid gap-1">
          {failed.slice(0, 20).map((step) => (
            <li key={step.step_key}>
              <strong>{step.step_key}</strong> <span className="text-quiet">{capital((step.error ?? "").replaceAll("_", " "))}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

const STEPS: Record<string, string> = {
  google_locations: "Read which profiles there are",
  google_listing: "Read each profile",
  google_reviews: "Read reviews from Google",
  google_figures: "Read performance",
  audit: "Audit listings",
  classify: "Read reviews",
  plan_replies: "Choose which reviews need a reply",
  reply: "Write replies",
  summarise: "Summarise the week",
  plan_posts: "Plan post dates",
  posts: "Write posts",
  finish: "Close items that no longer apply",
};

function Cost({ client }: { client: string | null }) {
  const [group, setGroup] = useState("workflow");
  const { data, error } = useQuery({
    queryKey: ["usage", group, client],
    queryFn: () => api.get<Schemas["Usage"]>(`/usage${query({ group_by: group, client_id: client })}`),
    placeholderData: (previous) => previous,
  });
  const me = useSession();
  const most = Math.max(...(data?.rows.map((row) => row.cost_usd) ?? [0]), 0);
  const named = (key: string) => {
    if (group === "client") return me.clientName(key);
    if (group === "day") return showDate(key);
    return group === "model" ? key : plain(key);
  };
  return (
    <Section title="AI cost, last 30 days">
      {data && data.total.calls > 0 && <CostFigures usage={data} />}
      <Tabs
        label="Group cost by"
        value={group}
        choices={["workflow", "task", "model", "client", "day"].map((key) => ({ key, label: `By ${key}` }))}
        onChange={setGroup}
      />
      {error && <Failed error={error} />}
      {data && data.rows.length === 0 && <Empty title="No AI calls yet">The listing audit uses code only, so it costs nothing.</Empty>}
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
                        className="h-3.5 min-w-0.5 rounded-r bg-[#7a3a86]"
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
        <p className="mt-2 text-quiet">
          {data.note} Prices checked on {showDate(data.prices_checked)}. {count(data.total.calls, "call")} in total.
        </p>
      )}
    </Section>
  );
}

/** Fractions of a cent matter here, so these costs are given per hundred texts. */
function CostFigures({ usage }: { usage: Schemas["Usage"] }) {
  const { total } = usage;
  const figures: [string, string][] = [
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
