"use client";

import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { Badge, ErrorState, Skeleton } from "@/components/ui";
import { Connection } from "@/features/google";
import { ClientPerformance } from "@/features/insights/performance";
import { LocationsTable } from "@/features/locations";
import { KeyFigures } from "@/features/overview/figures";
import { Decisions, Runs } from "@/features/overview/changes";
import { RunChecks } from "@/features/runs/start";
import type { Schemas } from "@/lib/api";
import { count } from "@/lib/format";
import { clientHref } from "@/lib/navigation";
import { useClient, useOverview } from "@/lib/queries";
import { useScope } from "@/lib/session";

import { ContentSummary, ListingSummary, ReviewSummary } from "./summaries";
import { SECTIONS } from "./tabs";

export function ClientPage({ section }: { section: string }) {
  const { client: id } = useScope();
  const { data, error, refetch } = useClient(id);
  const overview = useOverview().data;
  if (error)
    return (
      <>
        <PageHeader title="This client cannot be shown" trail={[["Clients", "/clients"]]} />
        <ErrorState error={error} retry={() => void refetch()} />
      </>
    );
  if (!data || !id) return <Skeleton rows={8} />;
  const rows = overview?.clients.filter((row) => row.client_id === id);
  return (
    <>
      <PageHeader title={data.client_name} trail={[["Clients", "/clients"]]}>
        <RunChecks />
      </PageHeader>
      <nav aria-label="Parts of this client" className="mb-6 flex gap-x-5 overflow-x-auto border-b border-line">
        {SECTIONS.map(({ key, label }) => (
          <Link
            key={key}
            href={clientHref(id, key)}
            aria-current={key === section ? "page" : undefined}
            className={`tap flex shrink-0 items-center border-b-2 pt-1 pb-2 transition-colors ${
              key === section ? "border-accent font-semibold text-ink" : "border-transparent text-muted hover:text-ink"
            }`}
          >
            {label}
          </Link>
        ))}
      </nav>
      {section === "" && (
        <>
          <KeyFigures client={id} rows={rows} />
          <Brand client={data} />
        </>
      )}
      {section === "locations" && <LocationsTable client={id} />}
      {section === "listings" && <ListingSummary client={id} />}
      {section === "reviews" && <ReviewSummary client={id} />}
      {section === "content" && <ContentSummary client={id} />}
      {section === "performance" && <ClientPerformance id={id} />}
      {section === "integrations" && <Connection id={id} />}
      {section === "activity" && (
        <div className="grid items-start gap-8 xl:grid-cols-2 [&>section]:mt-0">
          <Decisions client={id} all={overview?.decisions} />
          <Runs client={id} />
        </div>
      )}
    </>
  );
}

function Brand({ client }: { client: Schemas["ClientDetail"] }) {
  const rules = client.rules as { max_emojis: number; reply_max_characters: number; healthcare: boolean };
  return (
    <div className="panel mt-8 grid gap-x-10 gap-y-5 p-5 md:grid-cols-2">
      <div>
        <h2 className="text-section">Brand voice</h2>
        <p className="mt-1 max-w-prose">{client.brand_voice}</p>
        <h3 className="mt-4">Never say</h3>
        <ul className="mt-1.5 flex flex-wrap gap-1.5">
          {client.never_say.map((phrase) => (
            <li key={phrase}>
              <Badge look="outline">{phrase}</Badge>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h2 className="text-section">What every draft is checked for</h2>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          <li>{rules.max_emojis ? `At most ${count(rules.max_emojis, "emoji")}` : "No emojis"}</li>
          <li>Replies of {rules.reply_max_characters} characters or fewer</li>
          <li>No links, phone numbers, refunds or admissions of fault</li>
          {rules.healthcare && <li>Never implies that a reviewer is a patient</li>}
        </ul>
        {client.escalation_contact && (
          <>
            <h3 className="mt-4">Escalations go to</h3>
            <p className="mt-0.5">{client.escalation_contact}</p>
            <p className="text-muted">Internal only. It is never used in a reply.</p>
          </>
        )}
      </div>
    </div>
  );
}
