"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Download } from "@/components/download";
import { PageHeader } from "@/components/page-header";
import { LaneBadge } from "@/components/status";
import { Badge, EmptyState, ErrorState, Meter, Skeleton } from "@/components/ui";
import { Questions } from "@/features/listings/questions";
import { RunChecks } from "@/features/runs/start";
import { proofOf } from "@/features/work-item/evidence";
import { api, query, type Schemas } from "@/lib/api";
import { count, plain } from "@/lib/format";
import { useFilters } from "@/lib/session";

type Listing = Schemas["ListingOut"];
type Formula = {
  graded: Record<string, number>;
  pass_fail: Record<string, number>;
  min_photos: number;
  max_photo_age_days: number;
};

const FIELDS: Record<string, string> = {
  photo_count: "Enough photos",
  photo_freshness: "Recent photo",
  holiday_hours: "Holiday hours",
};
const VERDICTS: Record<string, string> = {
  same: "Same",
  equivalent: "Same, written differently",
  different: "Different",
  missing: "Missing",
  not_applicable: "Not expected",
};
const keyOf = (row: Listing) => `${row.location_id}:${row.listing_id ?? ""}`;

export function ListingsPage() {
  const { get, set } = useFilters();
  const client = get("client");
  const { data, error, refetch } = useQuery({
    queryKey: ["listings", client],
    queryFn: () => api.get<Schemas["ListingsPage"]>(`/listings${query({ client_id: client })}`),
  });
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;

  const rows = [...data.listings].sort((a, b) => (a.score ?? -1) - (b.score ?? -1) || b.findings.length - a.findings.length);
  const chosen = rows.find((row) => keyOf(row) === get("listing")) ?? rows.find((row) => row.location_id === get("location")) ?? rows[0];
  const found = rows.reduce((total, row) => total + row.findings.length, 0);

  return (
    <>
      <PageHeader title="Listing audits" about="Every Google listing compared with the client's official details.">
        <Download file="listing_audit.csv" client={client}>
          Download the audit
        </Download>
        <Download file="listing_scores.csv" client={client}>
          Download the scores
        </Download>
      </PageHeader>
      {!chosen ? (
        <EmptyState title="No listings audited yet" icon="listing" action={<RunChecks />}>
          The audit compares listings in code. It needs no AI and costs nothing.
        </EmptyState>
      ) : (
        <>
          <p className="-mt-2 mb-4 text-muted">
            {count(found, "issue")} across {count(new Set(rows.map((row) => row.location_id)).size, "location")}. The lowest scores
            come first.
          </p>
          <div className="grid items-start gap-6 xl:grid-cols-[21rem_minmax(0,1fr)]">
            <ul aria-label="Listings" className="border-t border-line xl:max-h-[calc(100dvh-11rem)] xl:overflow-y-auto">
              {rows.map((row) => {
                const open = row === chosen;
                return (
                  <li key={keyOf(row)} className={`border-b border-line ${open ? "bg-white shadow-[inset_4px_0_0_var(--color-accent)]" : ""}`}>
                    <button
                      type="button"
                      aria-current={open || undefined}
                      onClick={() => set({ listing: keyOf(row) })}
                      className="w-full px-4 py-3 text-left"
                    >
                      <span className="flex items-baseline justify-between gap-3">
                        <span className="font-semibold">{row.location_name}</span>
                        <span className="tabular-nums">{row.score ?? "None"}</span>
                      </span>
                      <span className="text-muted">
                        {row.match === "DUPLICATE_CANDIDATE" && `${row.listing_id}: `}
                        {row.findings.length ? row.findings.map((f) => plain(f.issue_type)).join(", ") : "No issues"}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
            <ListingDetail row={chosen} formula={data.formula as Formula} client={client} />
          </div>
          {data.advisories.length > 0 && <Questions rows={data.advisories} />}
        </>
      )}
    </>
  );
}

/** The form that was really compared, once spelling, abbreviations and number formats are taken out. */
const ComparedAs = ({ line, plain }: { line: Listing["comparison"][number]; plain?: string }) =>
  plain && line.verdict !== "same" ? <span className="block text-meta text-muted">Compared as {plain}</span> : null;

function ListingDetail({ row, formula, client }: { row: Listing; formula: Formula; client: string | null }) {
  const compared = row.comparison;
  const worth = { ...formula.graded, ...formula.pass_fail };
  return (
    <article className="panel min-w-0" aria-label={row.location_name}>
      <h2 className="text-section font-semibold">{row.location_name}</h2>
      <p className="mt-1 text-muted">
        {row.listing_id ? `Listing ${row.listing_id}. ${row.match_reason}` : row.match_reason}
      </p>

      {row.findings.length > 0 && (
        <ul className="mt-5 grid gap-3">
          {row.findings.map((finding) => (
            <li key={finding.issue_type + finding.current_value} className="border-l-4 border-warning pl-4">
              <p className="flex flex-wrap items-center gap-2">
                <strong>{plain(finding.issue_type)}</strong>
                <LaneBadge lane={finding.severity} />
                {finding.confirm_with_client && <Badge tone="warning">Confirm with the client</Badge>}
              </p>
              <p className="mt-1 max-w-prose">{finding.suggested_fix}</p>
              <p className="text-muted">{finding.method}</p>
              {proofOf(finding.evidence).map(([name, value]) => (
                <p key={name} className="text-muted">
                  {name}: {value}
                </p>
              ))}
              {finding.work_item_id && (
                <Link
                  href={`/approvals${query({ client, type: "fixes", item: finding.work_item_id })}`}
                  className="link"
                >
                  Decide on this fix
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}

      {compared.length > 0 && (
        <div className="mt-6 overflow-x-auto">
          <table className="grid-table min-w-150">
            <thead>
              <tr>
                <th>Field</th>
                <th>On Google</th>
                <th>Client record</th>
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {compared.map((line) => {
                const off = line.verdict === "different" || line.verdict === "missing";
                return (
                  <tr key={line.field}>
                    <td className="text-muted">{FIELDS[line.field] ?? plain(line.field)}</td>
                    <td className="max-w-64 break-words">
                      {off && line.listing_value ? <mark className="marked">{line.listing_value}</mark> : line.listing_value || "Empty"}
                      <ComparedAs line={line} plain={line.listing_plain} />
                    </td>
                    <td className="max-w-64 break-words">
                      {line.official_value || "Empty"}
                      <ComparedAs line={line} plain={line.official_plain} />
                    </td>
                    <td>
                      <span className={off ? "font-semibold" : "text-muted"}>{VERDICTS[line.verdict] ?? plain(line.verdict)}</span>
                      {line.reason && <span className="block text-muted">{line.reason}</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {row.score !== null && (
        <>
          <h3 className="mt-7 text-section font-semibold">Completeness score: {row.score} out of 100</h3>
          <p className="mt-1 max-w-prose text-muted">
            Points earned divided by points that apply. A detail that is present but wrong earns half. This is our own
            formula, not an industry standard.
          </p>
          <ul className="mt-3 grid gap-x-8 gap-y-2.5 sm:grid-cols-2">
            {Object.entries(row.components).map(([name, points]) => {
              const of = worth[name] ?? 0;
              return (
                <li key={name} className="grid grid-cols-[8.5rem_1fr_4.5rem] items-center gap-3">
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
        </>
      )}
    </article>
  );
}
