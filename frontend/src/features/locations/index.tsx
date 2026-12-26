"use client";

import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { Badge, Banner, Button, EmptyState, ErrorState, FilterBar, SearchInput, Skeleton, TableBox, Tabs } from "@/components/ui";
import { Rating, type Weekly } from "@/features/clients/ratings";
import { bySeverity, isDuplicate, issueName, neverAudited, type Listing } from "@/features/listings/audit";
import type { Schemas } from "@/lib/api";
import { area, count, plain } from "@/lib/format";
import { clientHref, locationHref } from "@/lib/navigation";
import { useClientDetails, useGoogleStates, useListings } from "@/lib/queries";
import { useFilters, useScope, useSession } from "@/lib/session";
import { laneOf } from "@/lib/status";

export function LocationsPage() {
  const { client } = useScope();
  return (
    <>
      <PageHeader title="Locations" about="Every place your clients run, how it looks on Google, and how its ratings are moving." />
      <LocationsTable client={client} />
    </>
  );
}

export type Place = Schemas["LocationOut"];
type Row = {
  place: Place;
  listings: Listing[];
  audited: boolean | undefined; // unknown while the audit loads, or when it could not be read
  google: Google;
};
type Google = { label: string; tone?: "warning" | "danger" | "success"; problem?: boolean };

/** Which Google profile belongs to the location. A mock is always named as one. */
export function googleOf(state: Schemas["GoogleOut"] | undefined, failed: boolean, id: string): Google {
  if (!state) return { label: failed ? "Not available" : "" };
  if (!state.state) return { label: state.mode === "off" ? "Switched off" : "Not connected" };
  if (state.state === "needs_reconnect") return { label: "Disconnected", tone: "danger", problem: true };
  const profile = state.locations.find((one) => one.location_id === id && one.mapping === "confirmed");
  if (!profile) return { label: "No profile matched", tone: "warning", problem: true };
  if (profile.gone_at) return { label: "No longer in the account", tone: "danger", problem: true };
  return { label: state.connected_to === "mock" ? "Matched on the mock" : "Matched", tone: state.connected_to === "mock" ? undefined : "success" };
}

const VIEWS: { key: string; label: string; has: (row: Row) => boolean }[] = [
  { key: "", label: "All", has: () => true },
  { key: "issues", label: "With issues", has: ({ listings }) => listings.some((one) => one.findings.length) },
  {
    key: "missing",
    label: "No Google listing",
    has: ({ listings }) => listings.some((one) => one.findings.some((finding) => finding.issue_type === "missing_listing")),
  },
  { key: "duplicates", label: "Possible duplicates", has: ({ listings }) => listings.some(isDuplicate) },
  { key: "falling", label: "Rating falling", has: ({ place }) => (place.summary as Weekly | null)?.rating_trend === "down" },
];

export function LocationsTable({ client }: { client: string | null }) {
  const { get, set } = useFilters();
  const { clientName, clients } = useSession();
  const details = useClientDetails(client);
  const audit = useListings(client);
  const google = useGoogleStates(client);
  const view = VIEWS.find((one) => one.key === get("view")) ?? VIEWS[0]!;
  const search = get("search") ?? "";
  const failed = details.find((one) => one.error);
  if (details.some((one) => one.isPending)) return <Skeleton rows={8} />;

  const unaudited = neverAudited(audit.data?.listings ?? []);
  const rows: Row[] = details
    .flatMap((one) => one.data?.locations ?? [])
    .map((place) => {
      const listings = audit.data?.listings.filter((one) => one.location_id === place.location_id) ?? [];
      const state = google.find((one) => one.client_id === place.client_id);
      return {
        place,
        listings,
        audited: audit.data && listings.length > 0 && !unaudited.has(place.client_id),
        google: googleOf(state?.data, Boolean(state?.error), place.location_id),
      };
    });
  const words = search.toLowerCase();
  const matching = rows.filter(
    ({ place }) => !words || `${place.name} ${place.address} ${place.phone} ${clientName(place.client_id)}`.toLowerCase().includes(words),
  );
  const shown = matching.filter(view.has);
  const named = !client && clients.length > 1;

  return (
    <>
      <Tabs
        label="View"
        value={view.key}
        choices={VIEWS.map(({ key, label, has }) => ({ key, label, count: key === "" || key === "falling" || audit.data ? matching.filter(has).length : undefined }))}
        onChange={(key) => set({ view: key || null })}
      />
      <FilterBar>
        <SearchInput
          label="Search locations"
          placeholder="Search by name, address or phone"
          value={search}
          onSearch={(text) => set({ search: text || null })}
          className="w-full sm:w-72"
        />
        {(search || view.key) && (
          <Button look="ghost" onClick={() => set({ search: null, view: null })}>
            Clear filters
          </Button>
        )}
      </FilterBar>
      {failed?.error && <ErrorState error={failed.error} retry={() => void failed.refetch()} />}
      {audit.error && (
        <Banner tone="warning" className="mb-3">
          The listing audit could not be read, so issues are missing from this table.
        </Banner>
      )}
      {shown.length === 0 ? (
        <EmptyState title={rows.length ? "No location matches" : "No locations yet"} icon="location">
          {rows.length ? "Clear the search or choose another view." : "They come with the client's data."}
        </EmptyState>
      ) : (
        <>
          <TableBox>
            <table className="grid-table min-w-220">
              <thead>
                <tr>
                  <th>Location</th>
                  {named && <th>Client</th>}
                  <th className="w-[24%]">Official address</th>
                  <th className="w-[22%]">Listing audit</th>
                  <th className="num">Score</th>
                  <th>Rating, last 28 days</th>
                  <th>Google profile</th>
                </tr>
              </thead>
              <tbody>
                {shown.map(({ place, listings, audited, google: profile }) => (
                  <tr key={place.client_id + place.location_id}>
                    <td>
                      <Link href={locationHref(place.client_id, place.location_id)} className="font-semibold underline-offset-3 hover:underline">
                        {area(place.name)}
                      </Link>
                      {place.status !== "open" && (
                        <span className="mt-1 block">
                          <Badge tone="warning">{plain(place.status)}</Badge>
                        </span>
                      )}
                    </td>
                    {named && (
                      <td>
                        <Link href={clientHref(place.client_id)} className="underline-offset-3 hover:underline">
                          {clientName(place.client_id)}
                        </Link>
                      </td>
                    )}
                    <td>
                      {place.address}
                      <span className="block text-muted">{place.phone}</span>
                    </td>
                    <td>
                      <Audit listings={listings} audited={audited} />
                    </td>
                    <td className="num">{listings.find((one) => !isDuplicate(one))?.score ?? ""}</td>
                    <td>
                      <Rating week={place.summary as Weekly | null} />
                    </td>
                    <td>
                      {profile.tone ? <Badge tone={profile.tone}>{profile.label}</Badge> : <span className="text-muted">{profile.label}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
          <p className="mt-2 text-muted">
            {shown.length === rows.length ? count(rows.length, "location") : `${shown.length} of ${count(rows.length, "location")}`}
          </p>
        </>
      )}
    </>
  );
}

function Audit({ listings, audited }: { listings: Listing[]; audited: boolean | undefined }) {
  if (audited === undefined) return null;
  if (!audited) return <span className="text-muted">Not audited yet</span>;
  const findings = listings.flatMap((one) => one.findings).sort(bySeverity);
  if (!findings.length) return <span className="text-success">No issues</span>;
  const worst = laneOf(findings[0]!.severity);
  return (
    <>
      <Badge tone={worst.tone}>
        {count(findings.length, "issue")}, {findings.length === 1 ? "" : "worst "}
        {worst.label.toLowerCase()}
      </Badge>
      <span className="mt-1 block text-meta text-muted">{[...new Set(findings.map((one) => issueName(one.issue_type)))].join(", ")}</span>
    </>
  );
}
