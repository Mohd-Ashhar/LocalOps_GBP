"use client";

import { useCallback } from "react";

import { Download } from "@/components/download";
import { LocationFilter, usePlaceName } from "@/components/location-filter";
import { PageHeader } from "@/components/page-header";
import { ListPanel, ListRow, Split, useSteps } from "@/components/split";
import { LaneBadge } from "@/components/status";
import { Badge, Button, EmptyState, ErrorState, FilterBar, FilterSelect, SegmentedControl, Skeleton, Tabs } from "@/components/ui";
import { RunChecks } from "@/features/runs/start";
import { area, count } from "@/lib/format";
import { useListings, useWorkItems } from "@/lib/queries";
import { useFilters, useScope, useSession } from "@/lib/session";
import { EVERY, laneOf } from "@/lib/status";

import { bySeverity, countOf, isDuplicate, issueName, keyOf, neverAudited, SEVERITIES, type Formula, type Listing } from "./audit";
import { ByHand, ListingDetail } from "./detail";
import { Questions } from "./questions";

/** What was already decided about the fixes, which the audit itself does not say. */
export const useFixes = (client: string | null) => useWorkItems({ client_id: client, type: ["listing_fix"], status: EVERY, limit: 500 }).data?.items;

export function ListingsPage() {
  const { get, set } = useFilters();
  const { client, location } = useScope();
  const { clientName, clients } = useSession();
  const place = usePlaceName();
  const { data, error, refetch } = useListings(client);
  const fixes = useFixes(client);
  const severity = get("severity") ?? "";
  const issue = get("issue");
  const perIssue = get("by") === "issue";
  const chosenKey = get("listing");

  const everything = data?.listings ?? [];
  const unaudited = neverAudited(everything);
  const here = everything.filter((row) => !location || row.location_id === location);
  const wanted = (row: Listing) => row.findings.filter((one) => (!severity || one.severity === severity) && (!issue || one.issue_type === issue));
  const narrowed = Boolean(severity || issue);
  const rows = here
    .filter((row) => !narrowed || wanted(row).length > 0)
    .sort(
      (a, b) =>
        Number(unaudited.has(a.client_id)) - Number(unaudited.has(b.client_id)) ||
        (a.score ?? -1) - (b.score ?? -1) ||
        b.findings.length - a.findings.length,
    );
  const issues = rows
    .flatMap((row) => wanted(row).map((finding, index) => ({ row, finding, key: `${keyOf(row)}#${finding.issue_type}${index}` })))
    .sort((a, b) => bySeverity(a.finding, b.finding));

  // On a wide screen the first one is open from the start. On a small one the list comes first.
  const ids = perIssue ? issues.map((one) => one.key) : rows.map(keyOf);
  const shown = ids.includes(chosenKey ?? "") ? chosenKey : (ids[0] ?? null);
  const row = perIssue ? issues.find((one) => one.key === shown)?.row : rows.find((one) => keyOf(one) === shown);
  const select = useCallback((id: string | null) => set({ listing: id }), [set]);
  useSteps(ids, chosenKey && shown, select);
  const narrow = (changes: Record<string, string | null>) => set({ ...changes, listing: null });

  const types = [...new Set(here.flatMap((one) => one.findings.map((finding) => finding.issue_type)))].sort();
  const places = new Set(here.filter((one) => !unaudited.has(one.client_id)).map((one) => one.location_id));
  const faulty = new Set(here.filter((one) => one.findings.length).map((one) => one.location_id));
  const total = here.reduce((sum, one) => sum + one.findings.length, 0);
  const named = !client && clients.length > 1;

  const header = (
    <PageHeader
      title="Listing audits"
      about={
        data && places.size > 0
          ? `${count(total, "issue")} at ${faulty.size} of ${count(places.size, "location")}. Every Google listing is compared with the client's official details.`
          : "Every Google listing compared with the client's official details."
      }
      place={place}
    >
      <Download file="listing_audit.csv" client={client}>
        Download the audit
      </Download>
      <Download file="listing_scores.csv" client={client}>
        Download the scores
      </Download>
    </PageHeader>
  );
  if (error || !data)
    return (
      <>
        {header}
        {error ? <ErrorState error={error} retry={() => void refetch()} /> : <Skeleton rows={8} />}
      </>
    );
  if (everything.length === 0)
    return (
      <>
        {header}
        <EmptyState title="Not audited yet" icon="listing" action={<RunChecks />}>
          The audit compares listings in code. It needs no AI and costs nothing.
        </EmptyState>
      </>
    );

  return (
    <>
      {header}
      <div className={chosenKey ? "hidden xl:block" : ""}>
        <ByHand />
        <Tabs
          label="Severity"
          value={severity}
          choices={[
            { key: "", label: "All", count: total },
            ...SEVERITIES.map((key) => ({ key, label: laneOf(key).label, count: countOf(here, key), tone: laneOf(key).tone })),
          ]}
          onChange={(key) => narrow({ severity: key || null })}
        />
        <FilterBar>
          <SegmentedControl
            label="Group by"
            value={perIssue ? "issue" : ""}
            choices={[
              { key: "", label: "By location" },
              { key: "issue", label: "By issue" },
            ]}
            onChange={(key) => narrow({ by: key || null })}
          />
          <FilterSelect label="Issue" value={issue ?? ""} onChange={(event) => narrow({ issue: event.target.value || null })}>
            <option value="">Any issue</option>
            {types.map((type) => (
              <option key={type} value={type}>
                {issueName(type)}
              </option>
            ))}
          </FilterSelect>
          <LocationFilter onChange={(id) => narrow({ location: id })} />
          {(narrowed || location) && (
            <Button look="ghost" onClick={() => narrow({ severity: null, issue: null, location: null })}>
              Clear filters
            </Button>
          )}
        </FilterBar>
      </div>

      {!row ? (
        <EmptyState title={narrowed ? "Nothing matches these filters" : "No issues found"} icon="check">
          {narrowed ? "Clear a filter to see more." : "Every listing agrees with the official details."}
        </EmptyState>
      ) : (
        <Split
          selected={chosenKey && shown}
          list={
            <ListPanel label="Listings">
              {perIssue
                ? issues.map(({ key, row: of, finding }) => (
                    <ListRow key={key} id={key} open={key === shown} onOpen={() => select(key)}>
                      <span className="flex items-start justify-between gap-2">
                        <span className="font-semibold">{issueName(finding.issue_type)}</span>
                        <LaneBadge lane={finding.severity} />
                      </span>
                      <span className="block text-meta text-muted">
                        {area(of.location_name)}
                        {named && `, ${clientName(of.client_id)}`}
                      </span>
                      <span className="mt-1 line-clamp-2">{finding.current_value || "Empty on Google"}</span>
                    </ListRow>
                  ))
                : rows.map((one) => (
                    <ListRow key={keyOf(one)} id={keyOf(one)} open={keyOf(one) === shown} onOpen={() => select(keyOf(one))}>
                      <span className="flex items-baseline justify-between gap-3">
                        <span className="font-semibold">{one.location_name}</span>
                        <span className="tabular-nums" title="Completeness score, out of 100">
                          {one.score ?? ""}
                        </span>
                      </span>
                      {unaudited.has(one.client_id) ? (
                        <span className="text-muted">Not audited yet</span>
                      ) : (
                        <span className="block text-muted">
                          {one.findings.length ? wanted(one).map((finding) => issueName(finding.issue_type)).join(", ") : "No issues"}
                        </span>
                      )}
                      {isDuplicate(one) && (
                        <span className="mt-1.5 flex">
                          <Badge tone="warning">Possible duplicate, {one.listing_id}</Badge>
                        </span>
                      )}
                    </ListRow>
                  ))}
            </ListPanel>
          }
          detail={
            <ListingDetail
              key={shown}
              row={row}
              formula={data.formula as Formula}
              fixes={fixes}
              client={client}
              audited={!unaudited.has(row.client_id)}
              onClose={() => select(null)}
            />
          }
          empty={
            <ListingDetail
              key={shown}
              row={row}
              formula={data.formula as Formula}
              fixes={fixes}
              client={client}
              audited={!unaudited.has(row.client_id)}
            />
          }
        />
      )}
      {data.advisories.length > 0 && <Questions rows={data.advisories} />}
    </>
  );
}
