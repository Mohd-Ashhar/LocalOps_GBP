"use client";

import { PageHeader } from "@/components/page-header";
import { Banner, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { LocationRatings } from "@/features/clients/ratings";
import { Performance } from "@/features/google/figures";
import { useClient, useClientDetails } from "@/lib/queries";
import { useOneClient } from "@/lib/session";

export function PerformancePage() {
  const client = useOneClient();
  return (
    <>
      <PageHeader title="Performance" about="How ratings and visits changed, each time against the 28 days before." />
      {client ? <ClientPerformance key={client} id={client} /> : <EveryClient />}
    </>
  );
}

export function ClientPerformance({ id }: { id: string }) {
  const { data, error, refetch } = useClient(id);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  if (data.locations.length === 0) return <EmptyState title="This client has no locations yet" icon="location" />;
  return (
    <>
      <LocationRatings clients={[data]} />
      <Performance client={id} />
    </>
  );
}

function EveryClient() {
  const details = useClientDetails(null);
  const failed = details.find((one) => one.error);
  if (details.some((one) => one.isPending)) return <Skeleton rows={8} />;
  return (
    <>
      {failed?.error && <ErrorState error={failed.error} retry={() => void failed.refetch()} />}
      <Banner className="mb-5">Choose a client in the menu to see Google&apos;s own figures too, such as calls and website clicks.</Banner>
      <LocationRatings clients={details.flatMap((one) => one.data ?? [])} />
    </>
  );
}
