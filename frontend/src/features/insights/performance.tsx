"use client";

import { ChooseClient } from "@/components/choose-client";
import { PageHeader } from "@/components/page-header";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { LocationRatings } from "@/features/clients/ratings";
import { Performance } from "@/features/google/figures";
import { useClient } from "@/lib/queries";

export function PerformancePage() {
  return (
    <>
      <PageHeader title="Performance" about="How ratings and visits changed, each time against the 28 days before." />
      <ChooseClient>{(id) => <OfClient key={id} id={id} />}</ChooseClient>
    </>
  );
}

function OfClient({ id }: { id: string }) {
  const { data, error, refetch } = useClient(id);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  if (data.locations.length === 0) return <EmptyState title="This client has no locations yet" icon="location" />;
  return (
    <>
      <LocationRatings client={data} />
      <Performance client={id} />
    </>
  );
}
