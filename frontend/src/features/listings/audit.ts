import type { Schemas } from "@/lib/api";
import { plain } from "@/lib/format";

export type Listing = Schemas["ListingOut"];
export type Finding = Listing["findings"][number];
export type Formula = {
  graded: Record<string, number>;
  pass_fail: Record<string, number>;
  min_photos: number;
  max_photo_age_days: number;
};

export const SEVERITIES = ["high", "medium", "low"] as const;
export const keyOf = (row: Listing) => `${row.location_id}:${row.listing_id ?? ""}`;
export const isDuplicate = (row: Listing) => row.match === "DUPLICATE_CANDIDATE";

const NAMES: Record<string, string> = {
  closed_still_listed: "Closed still listed",
  shown_as_closed: "Shown as closed",
  uncertain_match: "Uncertain match",
};
export const issueName = (type: string) => NAMES[type] ?? plain(type);

/** With all clients in one answer, the API also lists locations of a client that was never audited, and says that no
 *  listing matched them. An audited client always has a listing or a finding somewhere. */
export function neverAudited(rows: Listing[]): Set<string> {
  const audited = new Set(rows.filter((row) => row.listing_id || row.findings.length).map((row) => row.client_id));
  return new Set(rows.map((row) => row.client_id).filter((id) => !audited.has(id)));
}

export const bySeverity = (a: Finding, b: Finding) => SEVERITIES.indexOf(a.severity) - SEVERITIES.indexOf(b.severity);

export const countOf = (rows: Listing[], severity: string) =>
  rows.reduce((sum, row) => sum + row.findings.filter((one) => one.severity === severity).length, 0);
