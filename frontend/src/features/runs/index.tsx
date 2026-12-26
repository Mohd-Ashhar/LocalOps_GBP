"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { RunBadge } from "@/components/status";
import { Banner, Button, EmptyState, ErrorState, Meter, Section, Skeleton, TableBox, useToast } from "@/components/ui";
import { api, type Run, type Schemas } from "@/lib/api";
import { capital, plain, showCost, showDate, showSeconds, showTime } from "@/lib/format";
import { useRuns } from "@/lib/queries";
import { useFilters, useScope, useSession } from "@/lib/session";
import { ACTIVE_RUNS } from "@/lib/status";

import { RunChecks } from "./start";

export function RunsPage() {
  const me = useSession();
  const { client } = useScope();
  const { get, set } = useFilters();
  const chosen = get("run");
  const { data, error, refetch } = useRuns(client);
  return (
    <>
      <PageHeader title="Workflow runs" about="A run audits listings, reads reviews or plans posts for one client. Whatever it proposes waits in the approval queue.">
        <RunChecks look="primary" />
      </PageHeader>
      {chosen && <RunSteps id={chosen} />}
      <Section title="Runs">
        {error && <ErrorState error={error} retry={() => void refetch()} />}
        {!data && !error && <Skeleton />}
        {data?.length === 0 && (
          <EmptyState title="No runs yet" icon="run">
            {me.role === "viewer" ? "A CSM or an admin can start one." : "Press Run checks to audit listings, read reviews or plan posts."}
          </EmptyState>
        )}
        {data && data.length > 0 && (
          <TableBox>
            <table className="grid-table min-w-220">
              <thead>
                <tr>
                  <th>Started</th>
                  <th>Client</th>
                  <th>Day checked</th>
                  <th>What it checked</th>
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
                  <tr key={run.id} className={run.id === chosen ? "bg-accent-soft" : ""}>
                    <td>
                      {showTime(run.created_at)}
                      <span className="block text-meta text-muted">
                        {run.requested_by === "No person" ? "Started by LocalOps" : run.requested_by}
                      </span>
                    </td>
                    <td>{me.clientName(run.client_id)}</td>
                    <td className="whitespace-nowrap">{showDate(run.as_of)}</td>
                    <td>{run.parts.map(plain).join(", ")}</td>
                    <td>
                      <RunBadge status={run.status} />
                      {run.error && <span className="mt-1 block max-w-80 text-muted">{run.error}</span>}
                    </td>
                    <td className="num whitespace-nowrap">{run.seconds !== null && showSeconds(run.seconds)}</td>
                    <td className="num">
                      {run.steps_done} of {run.steps_total}
                      {ACTIVE_RUNS.includes(run.status) && run.steps_total > 0 && (
                        <span className="mt-1 ml-auto block w-16">
                          <Meter value={(100 * run.steps_done) / run.steps_total} label={`${run.steps_done} of ${run.steps_total} steps done`} />
                        </span>
                      )}
                      {run.steps_failed > 0 && <span className="block text-danger">{run.steps_failed} failed</span>}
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
    </>
  );
}

function RunSteps({ id }: { id: string }) {
  const me = useSession();
  const queries = useQueryClient();
  const toast = useToast();
  const { data, error } = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.get<Schemas["RunDetail"]>(`/runs/${id}`),
    refetchInterval: (state) => (state.state.data && ACTIVE_RUNS.includes(state.state.data.run.status) ? 1500 : false),
  });
  const change = useMutation({
    mutationFn: (what: "cancel" | "resume") => api.post<Run>(`/runs/${id}/${what}`),
    onSuccess: (_, what) => toast(what === "cancel" ? "The run was cancelled. What it finished stays." : "The run goes on with the steps that were not finished."),
    onSettled: () => {
      void queries.invalidateQueries({ queryKey: ["run", id] });
      void queries.invalidateQueries({ queryKey: ["runs"] });
    },
  });
  if (error) return <ErrorState error={error} />;
  if (!data) return <Skeleton />;
  const { run, steps, times } = data;
  const kinds = [...new Set(steps.map((step) => step.kind))];
  const failed = steps.filter((step) => step.status === "failed");
  return (
    <Section
      title={`Steps in the run of ${showTime(run.created_at)}`}
      aside={
        me.role !== "viewer" && (
          <span className="flex gap-2">
            {ACTIVE_RUNS.includes(run.status) && (
              <Button disabled={change.isPending} onClick={() => change.mutate("cancel")}>
                Cancel run
              </Button>
            )}
            {["failed", "partial", "cancelled"].includes(run.status) && (
              <Button look="primary" disabled={change.isPending} onClick={() => change.mutate("resume")}>
                Resume run
              </Button>
            )}
          </span>
        )
      }
    >
      {run.error && (
        <Banner tone="danger" className="mb-3">
          {run.error}
        </Banner>
      )}
      {change.error && <ErrorState error={change.error} />}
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
                  <td className={`num ${bad ? "font-semibold text-danger" : ""}`}>{bad}</td>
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
        <div className="panel mt-3">
          <h3>{failed.length === 1 ? "The step that failed" : `The ${failed.length} steps that failed`}</h3>
          <ul className="mt-1.5 grid gap-1">
            {failed.slice(0, 20).map((step) => (
              <li key={step.step_key}>
                <span className="font-medium">{STEPS[step.kind] ?? plain(step.kind)}</span>{" "}
                <span className="text-muted">
                  ({step.step_key}). {capital((step.error ?? "").replaceAll("_", " "))}
                </span>
              </li>
            ))}
          </ul>
          {failed.length > 20 && <p className="mt-1.5 text-muted">And {failed.length - 20} more.</p>}
        </div>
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

