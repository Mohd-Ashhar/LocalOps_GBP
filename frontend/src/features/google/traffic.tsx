"use client";

import { useQuery } from "@tanstack/react-query";

import { PeriodPicker, usePeriod } from "@/components/period";
import { MockBadge } from "@/components/status";
import { EmptyState, ErrorState, Figures, Section, TableBox } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { plain, showSeconds, showShare, showTime } from "@/lib/format";

type Row = Schemas["RequestRow"];

const showWait = (ms: number) => (ms < 1000 ? `${ms} ms` : showSeconds(ms / 1000));

/** "3 (2 live, 1 failed)" */
function split(states: Record<string, number>): string {
  const all = Object.values(states).reduce((sum, many) => sum + many, 0);
  const each = Object.entries(states).map(([state, many]) => `${many} ${plain(state).toLowerCase()}`);
  return all ? `${all} (${each.join(", ")})` : "None";
}

/** Requests to Google. Its errors are counted here, and errors of the AI under "AI cost". */
export function GoogleTraffic({ client }: { client: string | null }) {
  const days = usePeriod();
  const { data, error } = useQuery({
    queryKey: ["usage-google", client, days],
    queryFn: () => api.get<Schemas["GoogleUsage"]>(`/usage/google${query({ client_id: client, days })}`),
  });
  if (error) return <ErrorState error={error} />;
  if (!data || data.mode === "off") return null;
  const { total } = data;
  return (
    <Section
      title={`Google, last ${days} days`}
      aside={
        <span className="flex flex-wrap items-center gap-2">
          {data.mode === "mock" && <MockBadge />}
          <PeriodPicker />
        </span>
      }
    >
      {total.calls === 0 ? (
        <EmptyState title="No requests yet">Connect a client to Google. Every request is counted here.</EmptyState>
      ) : (
        <>
          <Figures
            of={[
              ["Requests that failed", showShare(total.failed)],
              ["Average answer time", `${showWait(total.average_ms)}. 95% within ${showWait(total.slow_ms)}`],
              ["Readings from Google", split(data.syncs)],
              ["Last complete reading", data.last_sync_at ? showTime(data.last_sync_at) : "None yet"],
              ["Replies and posts sent for publishing", split(data.publishing)],
              [
                "From sending until Google shows it",
                data.average_seconds_to_live === null ? "None yet" : `${showSeconds(data.average_seconds_to_live)} on average`,
              ],
            ]}
          />
          <Requests rows={data.rows} total={total} first="Request" named={(key) => GOOGLE[key] ?? key} />
          <Problems title="Errors from Google" rows={data.errors} />
        </>
      )}
    </Section>
  );
}

const GOOGLE: Record<string, string> = {
  "oauth.code": "Sign in",
  "oauth.refresh": "Refresh the access",
  "oauth.revoke": "Disconnect",
  "accounts.list": "Read accounts",
  "locations.list": "Read locations",
  "locations.get": "Read one location",
  "locations.getGoogleUpdated": "Read what customers see",
  "media.list": "Read photos",
  "reviews.list": "Read reviews",
  "reviews.get": "Read one review",
  "reviews.updateReply": "Publish a reply",
  "localPosts.list": "Read posts",
  "localPosts.get": "Read one post",
  "localPosts.create": "Publish a post",
  "performance.fetch": "Read performance",
};

/** What AI assistants asked for through the MCP server. A CSM sees only their own. */
export function AssistantTraffic({ mine }: { mine: boolean }) {
  const { data, error } = useQuery({
    queryKey: ["usage-assistants"],
    queryFn: () => api.get<Schemas["AssistantUsage"]>("/usage/assistants"),
  });
  if (error) return <ErrorState error={error} />;
  if (!data || data.total.calls === 0) return null;
  return (
    <Section title={mine ? "Your AI assistants, last 30 days" : "AI assistants, last 30 days"}>
      <Figures
        of={[
          ["Calls that were refused or failed", showShare(data.total.failed)],
          ["Decisions they asked a person for", split(data.confirmations)],
        ]}
      />
      <Requests rows={data.rows} total={data.total} first="Tool" named={(key) => key} />
      <Problems title="Why calls were refused or failed" rows={data.problems} />
    </Section>
  );
}

function Requests({ rows, total, first, named }: { rows: Row[]; total: Row; first: string; named: (key: string) => string }) {
  const retries = total.retried !== null;
  const cells = (row: Row) => (
    <>
      <td className="num">{row.calls}</td>
      <td className={`num ${row.failed.count ? "font-semibold text-danger" : ""}`}>{row.failed.count}</td>
      {row.retried && <td className="num">{row.retried.count}</td>}
      <td className="num">{showWait(row.average_ms)}</td>
      <td className="num">{showWait(row.slow_ms)}</td>
    </>
  );
  return (
    <TableBox>
      <table className="grid-table min-w-160">
        <thead>
          <tr>
            <th>{first}</th>
            <th className="num">Requests</th>
            <th className="num">Failed</th>
            {retries && <th className="num">Tried again</th>}
            <th className="num">Average time</th>
            <th className="num">95% within</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <td className="break-all">{named(row.key)}</td>
              {cells(row)}
            </tr>
          ))}
          <tr className="font-semibold">
            <td>Total</td>
            {cells(total)}
          </tr>
        </tbody>
      </table>
    </TableBox>
  );
}

function Problems({ title, rows }: { title: string; rows: Schemas["Counted"][] }) {
  if (rows.length === 0) return null;
  return (
    <>
      <h3 className="mt-6 mb-2 text-section">{title}</h3>
      <ul className="grid gap-1">
        {rows.map((row) => (
          <li key={row.key}>
            <strong>{row.count}</strong> {row.label}
          </li>
        ))}
      </ul>
    </>
  );
}
