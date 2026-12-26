"use client";

import { ChooseClient } from "@/components/choose-client";
import { PageHeader } from "@/components/page-header";
import { ErrorState, Skeleton } from "@/components/ui";
import { useClient } from "@/lib/queries";
import { useScope } from "@/lib/session";

import { GoogleSection } from "./connection";
import { GoogleTraffic } from "./traffic";

export function GooglePage() {
  const { client } = useScope();
  return (
    <>
      <PageHeader title="Google Business Profile" about="Connects a client's profiles, so that LocalOps can read listings and reviews, and publish what you approve." />
      <ChooseClient>{(id) => <Connection key={id} id={id} />}</ChooseClient>
      <GoogleTraffic client={client} />
    </>
  );
}

function Connection({ id }: { id: string }) {
  const { data, error, refetch } = useClient(id);
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton />;
  return <GoogleSection client={data} />;
}
