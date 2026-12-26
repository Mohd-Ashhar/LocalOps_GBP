"use client";

import Link from "next/link";

import { PageHeader } from "@/components/page-header";
import { ErrorState, Section } from "@/components/ui";
import { AssistantTraffic } from "@/features/google/traffic";
import { showTime } from "@/lib/format";
import { useConfirmations } from "@/lib/queries";
import { useSession } from "@/lib/session";

import { AccessTokens } from "./access-tokens";
import { VERBS } from "./confirm";

export function AssistantsPage() {
  const me = useSession();
  return (
    <>
      <PageHeader
        scope={false}
        title="AI assistants"
        about="Assistants such as Claude can work in LocalOps for you. They can never approve, reject or publish. They ask, and you decide."
      />
      <Requests />
      <AccessTokens />
      <AssistantTraffic mine={me.role !== "admin"} />
    </>
  );
}

function Requests() {
  const { data, error, refetch } = useConfirmations();
  if (error) return <ErrorState error={error} retry={() => void refetch()} />;
  return (
    <Section title="Waiting for your decision">
      {!data?.length ? (
        <p className="text-muted">Nothing to confirm. When an assistant asks you to approve, reject or publish something, it appears here.</p>
      ) : (
        <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface">
          {data.map((request) => (
            <li key={request.id}>
              <Link href={`/confirm?request=${request.id}`} className="block px-4 py-3 hover:bg-subtle">
                <span className="font-semibold">
                  {VERBS[request.action]}: {request.title}
                </span>
                <span className="block text-muted">
                  {request.asked_by} asked on {showTime(request.created_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
