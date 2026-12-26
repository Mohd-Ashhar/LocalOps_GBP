"use client";

import { useIsFetching } from "@tanstack/react-query";

import { PageHeader } from "@/components/page-header";
import { Button, ErrorState, Section, Skeleton } from "@/components/ui";
import { ClientTable } from "@/features/clients";
import { RunChecks } from "@/features/runs/start";
import { showTime } from "@/lib/format";
import { useOverview, useRefreshAll } from "@/lib/queries";
import { useScope } from "@/lib/session";

import { Attention } from "./attention";
import { Decisions, RatingChanges, Runs } from "./changes";
import { KeyFigures } from "./figures";

export function OverviewPage() {
  const { client } = useScope();
  const overview = useOverview();
  const refresh = useRefreshAll();
  const busy = useIsFetching() > 0;
  const rows = overview.data?.clients.filter((row) => !client || row.client_id === client) ?? [];
  const lastRun = rows
    .map((row) => row.last_run?.created_at)
    .filter((moment) => moment !== undefined)
    .sort()
    .at(-1);

  return (
    <>
      <PageHeader title="Overview" about={overview.data && (lastRun ? `Last run on ${showTime(lastRun)}` : "No run yet")}>
        <Button icon="run" disabled={busy} onClick={() => void refresh()}>
          Refresh
        </Button>
        <RunChecks look="primary" />
      </PageHeader>

      {overview.error && <ErrorState error={overview.error} retry={() => void overview.refetch()} />}
      <Attention key={client} client={client} rows={overview.data && rows} />
      <KeyFigures client={client} rows={overview.data && rows} />

      <Section title={client ? "How this client stands" : "Clients"}>
        {overview.data ? <ClientTable rows={rows} /> : !overview.error && <Skeleton rows={3} />}
      </Section>

      <RatingChanges client={client} />
      <div className="mt-8 grid items-start gap-x-8 gap-y-8 xl:grid-cols-2 [&>section]:mt-0">
        <Decisions client={client} all={overview.data?.decisions} />
        <Runs client={client} />
      </div>
    </>
  );
}
