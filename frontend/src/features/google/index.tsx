"use client";

import { PageHeader } from "@/components/page-header";
import { ErrorState, Skeleton } from "@/components/ui";
import { useClient } from "@/lib/queries";
import { useOneClient } from "@/lib/session";

import { GoogleSection } from "./connection";
import { EveryConnection } from "./every-client";
import { GoogleTraffic } from "./traffic";

export function GooglePage() {
  const client = useOneClient();
  return (
    <>
      <PageHeader title="Google Business Profile" about="Connects a client's profiles, so that LocalOps can read listings and reviews, and publish what you approve." />
      {client ? <Connection key={client} id={client} /> : <EveryConnection />}
      <GoogleTraffic client={client} />
    </>
  );
}

export function Connection({ id }: { id: string }) {
  const { data, error, refetch } = useClient(id);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  return <GoogleSection client={data} />;
}
