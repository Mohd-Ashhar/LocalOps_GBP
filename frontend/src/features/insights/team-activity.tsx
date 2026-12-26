"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { PeriodPicker, usePeriod } from "@/components/period";
import { EmptyState, ErrorState, Figures, Section, Skeleton, TableBox, Tabs } from "@/components/ui";
import { api, query, type Schemas } from "@/lib/api";
import { plain, PROBLEMS, showShare, showTime, TYPES } from "@/lib/format";
import { useScope } from "@/lib/session";

type Row = Schemas["FeedbackRow"];

function escalated({ opened, waiting, approved, rejected, closed, average_hours }: Schemas["Escalations"]): string {
  if (!opened) return "None";
  const now = Object.entries({ waiting, approved, rejected, closed })
    .filter(([, many]) => many > 0)
    .map(([name, many]) => `${many} ${name}`);
  const took = average_hours === null ? "" : `. Decided after ${average_hours} hours on average`;
  return `${opened} (${now.join(", ")})${took}`;
}
const orNone = (value: number | null, unit: string) => (value === null ? "None yet" : `${value} ${unit}`);

export function TeamActivityPage() {
  const { client } = useScope();
  return (
    <>
      <PageHeader title="Team activity" about="What people did with the drafts, counted from saved versions and decisions. LocalOps counts the whole team together, not each person.">
        <PeriodPicker />
      </PageHeader>
      <PeopleAndDrafts client={client} />
    </>
  );
}

/** What people did with the drafts. Counted from the saved versions and decisions, not estimated. */
export function PeopleAndDrafts({ client }: { client: string | null }) {
  const [shown, setShown] = useState<"edits" | "rejections">("edits");
  const days = usePeriod();
  const { data, error, refetch } = useQuery({
    queryKey: ["feedback", client, days],
    queryFn: () => api.get<Schemas["Feedback"]>(`/feedback${query({ client_id: client, days })}`),
  });
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  const examples = data[shown];
  return (
    <Section title={`What people did with the drafts, last ${days} days`}>
      <Figures
        of={[
          ["Drafts written by AI", String(data.written)],
          ["Waiting for a decision now", String(data.waiting)],
          ["Approved without a change", showShare(data.total.unchanged)],
          ["Arrived with a problem to fix", showShare(data.drafts_with_problems)],
          ["Accepted without the AI check", String(data.accepted_unchecked)],
          ["Escalated", escalated(data.escalations)],
        ]}
      />
      {data.total.decided === 0 ? (
        <EmptyState title="Nothing decided yet">Approvals, edits and rejections are counted here.</EmptyState>
      ) : (
        <>
          <TableBox>
            <table className="grid-table min-w-220">
              <thead>
                <tr>
                  <th>Kind</th>
                  <th className="num">Decided</th>
                  <th className="num">Approved</th>
                  <th className="num">Rejected</th>
                  <th className="num">Edited first</th>
                  <th className="num">Needed a person</th>
                  <th className="num">Edits, average</th>
                  <th className="num">Time to approval</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <tr key={row.key}>
                    <td>{TYPES[row.key] ?? row.key}</td>
                    <FeedbackCells row={row} />
                  </tr>
                ))}
                <tr className="font-semibold">
                  <td>Total</td>
                  <FeedbackCells row={data.total} />
                </tr>
              </tbody>
            </table>
          </TableBox>
          <p className="mt-2 mb-6 text-muted">
            &ldquo;Needed a person&rdquo; means that someone changed it, rejected it, or had to ask a question first.
          </p>
          <Tabs
            label="Examples"
            value={shown}
            choices={[
              { key: "edits", label: "Edited and approved", count: data.edits.length },
              { key: "rejections", label: "Rejected", count: data.rejections.length },
            ]}
            onChange={(key) => setShown(key as typeof shown)}
          />
          {examples.length === 0 && <p className="text-muted">None in this period.</p>}
          <ul className={examples.length ? "divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface" : ""}>
            {examples.map((draft) => (
              <li key={draft.item_id} className="px-4 py-3">
                <p className="flex flex-wrap items-baseline justify-between gap-2">
                  <Link
                    href={`/approvals${query({ client, view: "all", item: draft.item_id })}`}
                    className="link"
                  >
                    {draft.title}
                  </Link>
                  <span className="text-muted">{showTime(draft.decided_at)}</span>
                </p>
                <dl className="mt-2 grid gap-x-6 gap-y-2 md:grid-cols-2">
                  <div>
                    <dt className="text-meta text-muted">Written by AI</dt>
                    <dd>{draft.ai_text || "No draft"}</dd>
                  </div>
                  <div>
                    <dt className="text-meta text-muted">{shown === "edits" ? "Approved text" : "Why it was rejected"}</dt>
                    <dd>{shown === "edits" ? draft.final_text : (draft.reason ?? "No reason given")}</dd>
                  </div>
                </dl>
              </li>
            ))}
          </ul>
        </>
      )}
      {data.failures.length > 0 && <CommonFailures rows={data.failures} />}
    </Section>
  );
}

function CommonFailures({ rows }: { rows: Schemas["CheckFailure"][] }) {
  return (
    <>
      <h3 className="mt-8 mb-2 text-section">What the checks stopped most often</h3>
      <TableBox>
        <table className="grid-table min-w-100">
          <thead>
            <tr>
              <th>Problem</th>
              <th className="num">Drafts by AI</th>
              <th className="num">Edits by people</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.code}>
                <td>{PROBLEMS[row.code] ?? plain(row.code)}</td>
                <td className="num">{row.drafts}</td>
                <td className="num">{row.edits}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </>
  );
}

function FeedbackCells({ row }: { row: Row }) {
  return (
    <>
      <td className="num">{row.decided}</td>
      <td className="num">{showShare(row.approved)}</td>
      <td className="num">{showShare(row.rejected)}</td>
      <td className="num">{showShare(row.edited)}</td>
      <td className="num">{showShare(row.intervened)}</td>
      <td className="num">{orNone(row.average_edits, "")}</td>
      <td className="num">{orNone(row.average_hours_to_approval, "hours")}</td>
    </>
  );
}
