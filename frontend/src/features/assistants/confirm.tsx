"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import type { ReactNode } from "react";

import { Facts } from "@/components/facts";
import { PageHeader } from "@/components/page-header";
import { LaneBadge, StateBadge } from "@/components/status";
import { Banner, Button, ErrorState, Skeleton } from "@/components/ui";
import { Evidence } from "@/features/work-item/evidence";
import { api, type ItemDetail, type Schemas } from "@/lib/api";
import { showDate, showTime, TYPES } from "@/lib/format";
import { useFilters } from "@/lib/session";

import { AssistantsPage } from ".";

type Request = Schemas["ConfirmationOut"];
type Payload = Record<string, string>;

export const VERBS = { approve: "Approve", reject: "Reject", publish: "Publish" };
const CLOSED: Record<string, string> = {
  confirmed: "You confirmed this.",
  declined: "You declined this, so nothing was changed.",
  expired: "This request is older than 30 minutes, so it no longer counts. Ask the assistant again, or open the item.",
  outdated: "The text has changed since the assistant asked. Open the item to see the latest version.",
};

/** An AI assistant can only ask. The person it works for sees the exact text here and decides. */
export function ConfirmPage() {
  const id = useFilters().get("request");
  return id ? <OneRequest key={id} id={id} /> : <AssistantsPage />;
}

function OneRequest({ id }: { id: string }) {
  const queries = useQueryClient();
  const request = useQuery({ queryKey: ["confirmation", id], queryFn: () => api.get<Request>(`/confirmations/${id}`) });
  const about = request.data?.work_item_id;
  const item = useQuery({
    queryKey: ["work-item", about],
    queryFn: () => api.get<ItemDetail>(`/work-items/${about}`),
    enabled: Boolean(about),
  });
  const decide = useMutation({
    mutationFn: ({ answer, note }: { answer: "confirm" | "decline"; note?: string }) =>
      api.post<Request>(`/confirmations/${id}/${answer}`, answer === "confirm" ? { note: note || null } : {}),
    onSettled: () => queries.invalidateQueries(), // the item, the queue and the counts may all have changed
  });
  const error = request.error ?? item.error;
  if (error)
    return (
      <>
        <PageHeader scope={false} title="This request cannot be shown" />
        <ErrorState error={error} />
      </>
    );
  if (!request.data || !item.data) return <Skeleton />;

  const { action, state, version_no, asked_by, created_at, reason, item_status } = request.data;
  const detail = item.data;
  const version = detail.versions.find((one) => one.version_no === version_no);
  const what = TYPES[detail.item.type]!.toLowerCase();
  const publishing = action === "publish" ? detail.publishing : null;
  const label = !publishing
    ? VERBS[action]
    : { simulated: "Publish (simulated)", mock: "Publish to the mock", live: "Publish to Google" }[publishing.mode];
  const needsNote = action === "reject" || (action === "approve" && Boolean(detail.needs_confirmation));
  return (
    <>
      <PageHeader
        scope={false}
        title={state === "waiting" ? `${VERBS[action]} this ${what}?` : `Request to ${action} a ${what}`}
        about={`${asked_by} asked for this on ${showTime(created_at)}.${
          state === "waiting" ? " It cannot decide anything itself. Nothing happens until you press a button below." : ""
        }`}
      />

      <article className="panel p-0!" aria-label={detail.item.title}>
        <header className="border-b border-line px-5 py-4">
          <h2 className="text-section">{detail.item.title}</h2>
          <p className="mt-1.5 flex flex-wrap items-center gap-2 text-muted">
            <LaneBadge lane={detail.item.lane} />
            <StateBadge of={{ status: item_status }} />
            <span>
              {TYPES[detail.item.type]} for {detail.item.location_name}, version {version_no}
            </span>
          </p>
        </header>
        <div className="grid lg:grid-cols-2">
          <Half title="What it is about">
            <Evidence detail={detail} />
          </Half>
          <Half title={`What you would ${action}`}>
            {version && <Words type={detail.item.type} payload={version.payload as Payload} />}
            {state === "waiting" ? (
              <form
                className="mt-5 grid gap-4 border-t border-line pt-4"
                onSubmit={(event) => {
                  event.preventDefault();
                  decide.mutate({ answer: "confirm", note: String(new FormData(event.currentTarget).get("note") ?? "") });
                }}
              >
                {publishing?.mode === "live" && (
                  <Banner tone="warning">Customers will see this on Google.</Banner>
                )}
                {needsNote && (
                  <label>
                    {action === "approve" && <span className="mb-1 block">{detail.needs_confirmation}</span>}
                    <span className="mb-1 block text-muted">
                      {action === "reject"
                        ? `Why is it wrong or not needed? ${reason ? "The assistant suggests:" : ""}`
                        : "Who confirmed it, and when?"}
                    </span>
                    <textarea
                      name="note"
                      required
                      rows={3}
                      maxLength={1000}
                      defaultValue={action === "reject" ? (reason ?? "") : ""}
                      className="field w-full"
                    />
                  </label>
                )}
                {decide.error && <ErrorState error={decide.error} />}
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" look="primary" busy={decide.isPending}>
                    {label}
                  </Button>
                  <Button disabled={decide.isPending} onClick={() => decide.mutate({ answer: "decline" })}>
                    Decline the request
                  </Button>
                </div>
              </form>
            ) : (
              <Banner role="status" tone={state === "confirmed" ? "success" : "neutral"} className="mt-5">
                {CLOSED[state]}
              </Banner>
            )}
            <p className="mt-4">
              <Link href={`/approvals?item=${detail.item.id}`} className="link">
                Open the item with its history
              </Link>
            </p>
          </Half>
        </div>
      </article>
    </>
  );
}

const Half = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="border-line px-5 py-5 lg:first:border-r" aria-label={title}>
    <h3 className="mb-3">{title}</h3>
    {children}
  </section>
);

function Words({ type, payload }: { type: string; payload: Payload }) {
  if (type === "listing_fix") {
    return (
      <Facts
        rows={[
          ["Correct value", payload.correct_value],
          ["What to do", payload.suggested_fix],
        ]}
      />
    );
  }
  return (
    <>
      <p className="text-read whitespace-pre-wrap">{payload.text}</p>
      {payload.post_date && (
        <Facts
          rows={[
            ["Post date", showDate(payload.post_date)],
            ["Button", payload.cta],
          ]}
        />
      )}
    </>
  );
}
