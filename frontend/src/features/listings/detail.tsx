import Link from "next/link";
import type { ReactNode } from "react";

import { LaneBadge, StateBadge } from "@/components/status";
import { Badge, Banner, IconButton, Meter } from "@/components/ui";
import { proofOf } from "@/features/work-item/evidence";
import { query, type ItemSummary } from "@/lib/api";
import { plain } from "@/lib/format";
import { locationHref } from "@/lib/navigation";

import { bySeverity, isDuplicate, issueName, type Finding, type Formula, type Listing } from "./audit";

const FIELDS: Record<string, string> = {
  photo_count: "Enough photos",
  photo_freshness: "Recent photo",
  holiday_hours: "Holiday hours",
};
const VERDICTS: Record<string, ReactNode> = {
  same: <span className="text-muted">Match</span>,
  equivalent: <span className="text-muted">Match, written differently</span>,
  different: (
    <Badge tone="danger" icon="close">
      Mismatch
    </Badge>
  ),
  missing: (
    <Badge tone="warning" icon="alert">
      Missing
    </Badge>
  ),
  not_applicable: <span className="text-muted">Not expected</span>,
};

/** One Google listing against the client's official details, and what to do about each difference. */
export function ListingDetail({
  row,
  formula,
  fixes,
  client,
  audited = true,
  onClose,
  linked = true,
}: {
  row: Listing;
  formula: Formula;
  fixes?: ItemSummary[]; // to say what was decided already
  client: string | null;
  audited?: boolean;
  onClose?: () => void;
  linked?: boolean; // to the page of its location
}) {
  const sure = row.findings.filter((one) => !one.confirm_with_client).sort(bySeverity);
  const ask = row.findings.filter((one) => one.confirm_with_client).sort(bySeverity);
  const list = (findings: Finding[]) => (
    <ul className="grid gap-3">
      {findings.map((finding) => (
        <Issue
          key={finding.issue_type + finding.current_value}
          finding={finding}
          fix={fixes?.find((one) => one.id === finding.work_item_id)}
          client={client}
        />
      ))}
    </ul>
  );
  return (
    <article className="min-w-0 rounded-lg border border-line bg-surface" aria-label={row.location_name}>
      <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div className="min-w-0">
          <h2 className="text-section">{row.location_name}</h2>
          <p className="text-muted">
            {audited
              ? row.listing_id
                ? `${isDuplicate(row) ? "Possible duplicate, listing" : "Listing"} ${row.listing_id}. ${row.match_reason}`
                : row.match_reason
              : "Not audited yet"}
          </p>
          {linked && (
            <Link href={locationHref(row.client_id, row.location_id)} className="link">
              Everything about this location
            </Link>
          )}
        </div>
        {onClose && <IconButton icon="close" label="Back to the list" onClick={onClose} className="xl:hidden" />}
      </header>

      {!audited && <p className="px-5 py-5">Nothing was compared for this client so far. Run the listing audit to see how its listings look on Google.</p>}

      {sure.length > 0 && (
        <section className="border-b border-line px-5 py-5" aria-label="Issues">
          <h3 className="mb-3">{sure.length === 1 ? "One issue" : `${sure.length} issues`}</h3>
          {list(sure)}
        </section>
      )}
      {ask.length > 0 && (
        <section className="border-b border-line px-5 py-5" aria-label="Ask the client first">
          <h3>Ask the client first</h3>
          <p className="mb-3 text-muted">The data alone does not settle these. Confirm them before you approve a fix.</p>
          {list(ask)}
        </section>
      )}
      {audited && row.findings.length === 0 && (
        <p className="border-b border-line px-5 py-4 text-success">{row.listing_id ? "No issues on this listing." : "No listing, and none is needed."}</p>
      )}

      {row.comparison.length > 0 && (
        <section className="border-b border-line py-5" aria-label="Comparison">
          <h3 className="mb-1 px-5">Compared with the official details</h3>
          <div className="relative overflow-x-auto">
            <table className="grid-table min-w-150 [&_td:first-child]:pl-5! [&_th:first-child]:pl-5!">
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Official details</th>
                  <th>Google listing</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {row.comparison.map((line) => {
                  const off = line.verdict === "different" || line.verdict === "missing";
                  return (
                    <tr key={line.field}>
                      <td className="text-muted">{FIELDS[line.field] ?? plain(line.field)}</td>
                      <td className="max-w-64 break-words">
                        {line.official_value || <span className="text-muted">Empty</span>}
                        <ComparedAs line={line} plain={line.official_plain} />
                      </td>
                      <td className="max-w-64 break-words">
                        {off && line.listing_value ? (
                          <mark className="marked">{line.listing_value}</mark>
                        ) : (
                          line.listing_value || <span className="text-muted">Empty</span>
                        )}
                        <ComparedAs line={line} plain={line.listing_plain} />
                      </td>
                      <td>
                        {VERDICTS[line.verdict] ?? plain(line.verdict)}
                        {line.reason && <span className="mt-0.5 block text-meta text-muted">{line.reason}</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {row.score !== null && <Score row={row} formula={formula} />}
    </article>
  );
}

/** The form that was really compared, once spelling, abbreviations and number formats are taken out. */
const ComparedAs = ({ line, plain }: { line: Listing["comparison"][number]; plain?: string }) =>
  plain && line.verdict !== "same" ? <span className="block text-meta text-muted">Compared as {plain}</span> : null;

function Issue({ finding, fix, client }: { finding: Finding; fix?: ItemSummary; client: string | null }) {
  const decided = fix && fix.status !== "PENDING_REVIEW";
  return (
    <li className="rounded-md border border-line px-4 py-3">
      <p className="flex flex-wrap items-center gap-2">
        <strong className="font-semibold">{issueName(finding.issue_type)}</strong>
        <LaneBadge lane={finding.severity} />
        {decided && <StateBadge of={fix} />}
      </p>
      <p className="mt-1 max-w-prose">{finding.suggested_fix}</p>
      <details className="fold mt-2">
        <summary className="font-medium! text-muted">How we know</summary>
        <div className="mt-1 max-w-prose pl-3.5 text-muted">
          <p>{finding.method}</p>
          {proofOf(finding.evidence).map(([name, value]) => (
            <p key={name}>
              {name}: {value}
            </p>
          ))}
        </div>
      </details>
      {finding.work_item_id && (
        <Link
          href={`/approvals${query({ client, type: "fixes", view: decided ? "all" : null, item: finding.work_item_id })}`}
          className="link mt-2 inline-block"
        >
          {decided ? "See the decision" : "Decide on this fix"}
        </Link>
      )}
    </li>
  );
}

function Score({ row, formula }: { row: Listing; formula: Formula }) {
  const worth = { ...formula.graded, ...formula.pass_fail };
  return (
    <section className="px-5 py-5" aria-label="Completeness score">
      <h3>Completeness score: {row.score} out of 100</h3>
      {row.capped_by && (
        <p className="mt-0.5 max-w-prose font-medium">
          Held at {row.score} because of a serious fault: {issueName(row.capped_by).toLowerCase()}. The points below still count once it
          is fixed.
        </p>
      )}
      <p className="mt-0.5 max-w-prose text-muted">
        Points earned divided by points that apply. A detail that is present but wrong earns half. This is our own formula, not an
        industry standard.
      </p>
      <ul className="mt-3 grid gap-x-8 gap-y-2.5 sm:grid-cols-2">
        {Object.entries(row.components).map(([name, points]) => {
          const of = worth[name] ?? 0;
          return (
            <li key={name} className="grid grid-cols-[8.5rem_minmax(0,1fr)_4.5rem] items-center gap-3">
              <span>{FIELDS[name] ?? plain(name)}</span>
              {points === null ? (
                <span className="col-span-2 text-muted">Does not apply</span>
              ) : (
                <>
                  <Meter value={(100 * points) / of} label={`${points} of ${of} points`} />
                  <span className="text-right tabular-nums">
                    {points} of {of}
                  </span>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Said wherever fixes are shown, because approving one changes nothing on Google. */
export const ByHand = () => (
  <Banner className="mb-4">
    LocalOps never changes a listing. After a fix is approved, a person makes the change in Business Profile Manager.
  </Banner>
);
